# Phase 5 推荐延迟：Linux 记录的分析

> 2026-12-29 更正：下面的“处理器”取自 `cpu_ms`，在这台机器上它包含被虚拟机拿走的时间，比代码真正的计算量大。第二轮的记录、更正后的归因和部署建议见 [phase5-linux-r2.md](phase5-linux-r2.md)。

数据来自集成负责人 2026-12-28 的联调记录（四个提交的临时合成，没有合并）：5,000 部自编电影，30 人，每人间隔 2 秒，20 秒，真实 HTTP，会话写入 PostgreSQL，`fsync` 和 `synchronous_commit` 都开着，9 个处理器。后端为 `d7d4eeb`。五次运行都没有错误，4 个进程、12 人的完整流程也通过了。

```
python -m tests.integration.phase4 load --personalization structured --workers 2 --people 30 --seconds 20
python -m tests.integration.phase4 load --personalization structured --workers 4 --people 30 --seconds 20
python -m tests.integration.phase4 load --personalization structured --workers 4 --people 30 --seconds 20 --mixed
```

## 结论

- **2 个进程没有达到 300 毫秒。** 两次的 P95 是 1,475 和 335。
- **4 个进程三次都达到**：142、210，混合负载 229。
- 按这份记录，30 人时应当用 4 个进程。标准、持久化和压测流程都没有改动。
- 同样的配置，2 个进程的两次相差 4.4 倍，4 个进程的两次相差 1.5 倍。单次结果不能说明原因，下面只写两次都出现的现象。
- 更早的 Phase 4 评审在 Linux 上测过 2 个进程，P95 为 149（当时的压测工具有缺陷，数字偏高）。所以 2 个进程的结果从 149 到 1,475 都出现过，不能用其中任何一次下结论。
- 第三轮评审的对照实验已经得出“慢请求慢在等处理器，不是等数据库”，这份记录与它一致，见[当时的结论](progress.md#phase-4-第三轮评审性能专项排查)。

## 分段

单位毫秒，P50 / P95。各段分别取分位数，不能相加。

| 运行 | 请求 | 客户端 | 排队进入 | 等排序锁 | 排序 | 数据库往返 | 其中提交 | 处理器 | 被虚拟机拿走的处理器 |
|---|---|---|---|---|---|---|---|---|---|
| 2 进程，第一次 | 255 | 220 / **1,475** | 1.7 / 32 | 0 / 672 | 43 / 175 | 78 / 458 | 6.7 / 91 | 65 / 192 | 0.64 |
| 2 进程，第二次 | 282 | 98 / **335** | 0.9 / 8.6 | 0 / 42 | 35 / 81 | 16 / 191 | 1.9 / 33 | 54 / 97 | 0.23 |
| 4 进程，第一次 | 288 | 86 / 142 | 0.9 / 8.0 | 0 / 0 | 37 / 78 | 15 / 60 | 1.7 / 12 | 55 / 103 | 0.25 |
| 4 进程，第二次 | 284 | 84 / 210 | 1.0 / 6.3 | 0 / 25 | 36 / 86 | 14 / 87 | 1.4 / 16 | 56 / 106 | 0.31 |
| 4 进程，混合 | 299 | 推荐 85 / 229 | 0.9 / 7.2 | 0 / 0 | 50 / 89 | 14 / 93 | 1.2 / 8.5 | 68 / 108 | 0.14 |

混合负载里的其他操作，P50 / P95：解释 16 / 51，搜索 28 / 63，从搜索结果点喜欢 99 / 197。混合负载的推荐只有 75 次，它的 P95 由最慢的 4 次决定，误差较大。

最慢的 5% 比中间的请求多花的时间：

| 运行 | 共多出 | 等排序锁 | 数据库往返 | 排序 | 处理器 | 同时在处理的请求（中间 / 最慢） |
|---|---|---|---|---|---|---|
| 2 进程，第一次 | 1,643 | 699 | 513 | 87 | 114 | 4.8 / 15.2 |
| 2 进程，第二次 | 350 | 38 | 214 | 20 | 18 | 2.3 / 8.8 |
| 4 进程，第一次 | 87 | 0 | 14 | 48 | 61 | 2.0 / 2.0 |
| 4 进程，第二次 | 156 | 34 | 60 | 24 | 23 | 1.4 / 4.3 |

## 三类时间

**数据库自己几乎不忙。** 单独问一次 0.07 到 0.17 毫秒，写一次 0.5 到 1.0 毫秒，最慢的一次写 3.7 毫秒。每 50 毫秒看一次正在处理的会话，平均每次只有 0.07 到 0.13 个在计算、不到 0.02 个在等磁盘。同时却有 1.69 个（2 进程，第一次）或 0.15 到 0.56 个（其余）打开着事务，在等应用发下一句。所以“数据库往返”是从应用一侧量的，里面大部分是应用拿到结果后没有轮到处理器，**不能读成数据库慢**。

**排序本身稳定。** P50 一直是 35 到 50 毫秒。它变长时处理器时间一起变长，与抢处理器一致。

**等待的是调度。** 每个进程同一时刻只有一个线程能执行 Python，排序又按进程排队。请求凑到一起时，等锁、等处理器和“数据库往返”一起变长，正是最慢的那些请求里看到的。2 个进程时，同时处理的请求从 2 到 5 个升到 9 到 15 个；4 个进程时在 4 个左右或更少。

## 这能解释多少

用只有“处理器时间加等待”的排队模型算过（30 人，间隔 2 秒，每组 60 次，没有虚拟机抢占，也没有别的程序）：

| 每个请求的处理器时间 | 2 个进程的 P95（中位数 / 十次里最差的一次） | 4 个进程 |
|---|---|---|
| 55 毫秒 | 173 / 209 | 135 / 161 |
| 65 毫秒 | 219 / 274 | 165 / 196 |
| 100 毫秒（处理器被抢占时） | 470 / 647 | 287 / 357 |

- 2 个进程在理想情况下也只剩很少的余量，处理器稍慢就会超过 300。这是最可能的主要原因。
- 第一次的 1,475 远超模型。那次被虚拟机拿走的处理器最多（0.64 个），两者同时出现，但**只有一次，不能断定是它造成的**。
- 模型是简化的：没有排序锁、垃圾回收和网络，只用来判断量级。它不是测量结果。

## 没有改代码的原因

记录里没有慢查询，也没有找到某一段单独造成超标。把 P95 降到标准以下的是进程数，这是部署配置，不属于后端目录。若以后要让 2 个进程也达标，方向是减少每次排序的处理器时间（35 到 50 毫秒，占一半以上），这在推荐模块里。

## 本轮在开发机上的数字

开发机没有 Linux、Docker 或 WSL，**没有做 Linux 压测**。下面是 Windows、1 个进程、本轮代码各一次，只用来确认没有明显变慢，不能代替验收，也不能与上面的表直接比较。Windows 上多个进程会卡在 `accept()`，所以不测。

| 毫秒，P50 / P95 | 请求 | 错误 | 推荐 | 等排序锁 | 排序 | 数据库往返 | 处理器 |
|---|---|---|---|---|---|---|---|
| 普通 | 282 | 0 | 65 / 212 | 0 / 6 | 14 / 30 | 13 / 123 | 16 / 47 |
| 混合 | 303 | 0 | 74 / 218（75 次） | 0 / 12 | 22 / 36 | 12 / 126 | 31 / 63 |

混合负载里：解释 8 / 17，搜索 18 / 28，从搜索结果点喜欢 83 / 257。最慢的 5% 同样是同时处理的请求变多（3.0 变成 10.9），数据库会话里最多的仍是等应用。

本轮只在**空列表**时多查片库，有列表时的路径没有变。单人依次请求，5,000 部电影：有列表 10.7 / 13.1 毫秒，空列表 17.2 / 19.0 毫秒，其中逐条试条件 7.5 / 8.5 毫秒。

## 仍需在 Linux 上做的

- 用本轮的提交再测 4 个进程，普通和混合各至少三次，取 P95 的中位数，并记下每次的 `stolen`。
- 混合负载延长到 60 秒，让推荐超过 200 次，P95 才可靠。

## 附：排队模型

只用标准库，约几秒跑完，不访问任何服务。

```python
"""Closed loop: 30 people, 2 s pause, each request 1 of `workers` processes (kept per connection), CPU shared within a process (one at a time).
A request: cpu ms of its own, then waits of its own (database) that take no CPU. No stolen time, no other processes."""
import heapq, random, statistics, sys
def run(workers, cpu, seed, seconds=20, people=30, pause=2.0, wait=0.015, slices=6):
    r=random.Random(seed); t=0; events=[]; busy=[0.0]*workers; out=[]
    # each request = `slices` alternating pieces of cpu and wait; every piece queues FIFO for its process
    for p in range(people): heapq.heappush(events,(r.random()*pause,p,"new",None))
    home={p:r.randrange(workers) for p in range(people)}
    while events:
        t,p,kind,job=heapq.heappop(events)
        if t>seconds: break
        if kind=="new":
            total=cpu(r); job=[t,[total/slices]*slices]
        start,left=job
        if not left:
            out.append((t-start)*1000); heapq.heappush(events,(t+pause,p,"new",None)); continue
        w=home[p]; piece=left.pop(); begin=max(t,busy[w]); busy[w]=begin+piece
        heapq.heappush(events,(busy[w]+wait/slices*r.expovariate(1),p,"go",job))
    out.sort(); return out[len(out)//2], out[int(len(out)*.95)]
for name,mean in (("55 ms",.055),("65 ms",.065),("100 ms",.100)):
    cpu=lambda r,m=mean: m*r.lognormvariate(-0.06,0.35)
    for w in (1,2,4):
        res=[run(w,cpu,s) for s in range(60)]
        p95=sorted(x[1] for x in res)
        print(f"cpu {name} workers {w}: P50 {statistics.median(x[0] for x in res):.0f}  P95 median {p95[30]:.0f}, one run in ten above {p95[54]:.0f}")
```
