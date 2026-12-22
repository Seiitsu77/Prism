import { useMemo, useState } from 'react';
import { Cpu } from 'lucide-react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import {
  buildResourceSummary,
  formatResourceValue,
  type BenchmarkReport,
} from '../../lab/reportSchema';

interface ResourceEfficiencyCardProps {
  report: BenchmarkReport;
  visibleModels: ReadonlySet<string>;
}

type ResourceMetric = 'training_seconds' | 'model_size_mb' | 'peak_memory_mb';

const RESOURCE_TABS: ReadonlyArray<{
  key: ResourceMetric;
  label: string;
  unit: string;
  hint: string;
}> = [
  { key: 'training_seconds', label: '训练耗时', unit: 's', hint: '单模型一次训练耗时（越低越好，不跨预算求和）' },
  { key: 'model_size_mb', label: '模型体积', unit: 'MB', hint: '模型持久化大小（越低越好）' },
  { key: 'peak_memory_mb', label: '峰值内存', unit: 'MB', hint: '进程/模型评估峰值内存（越低越好）' },
];

export function ResourceEfficiencyCard({ report, visibleModels }: ResourceEfficiencyCardProps) {
  const [metric, setMetric] = useState<ResourceMetric>('training_seconds');

  const summary = useMemo(
    () => buildResourceSummary(report, visibleModels),
    [report, visibleModels],
  );

  const activeTab = RESOURCE_TABS.find((t) => t.key === metric) ?? RESOURCE_TABS[0];

  const { chartRows, missingModels } = useMemo(() => {
    const rows: Array<{ model: string; label: string; color: string; value: number }> = [];
    const missing: string[] = [];
    for (const row of summary) {
      const value = row[metric];
      if (value === null) {
        missing.push(row.label);
      } else {
        rows.push({ model: row.model, label: row.label, color: row.color, value });
      }
    }
    return { chartRows: rows, missingModels: missing };
  }, [summary, metric]);

  return (
    <section
      className="lab-card"
      aria-label="资源效率对比"
      data-testid="lab-resource-card"
    >
      <div className="lab-card-head">
        <div>
          <h2 className="lab-card-title">
            <Cpu size={16} />
            <span>资源效率对比</span>
          </h2>
          <p className="lab-card-sub">
            {activeTab.hint}。同一模型在各反馈预算间仅取一条记录展示，绝不累加。
          </p>
        </div>

        <div className="lab-chip-row" role="group" aria-label="选择资源指标">
          {RESOURCE_TABS.map((tab) => (
            <button
              key={tab.key}
              type="button"
              className={`filter-chip ${metric === tab.key ? 'is-selected' : ''}`}
              aria-pressed={metric === tab.key}
              onClick={() => setMetric(tab.key)}
            >
              {tab.label}
            </button>
          ))}
        </div>
      </div>

      {chartRows.length === 0 ? (
        <p className="lab-chart-note">
          当前可见模型在「{activeTab.label}」上暂无测量值（未补零）。
        </p>
      ) : (
        <div className="lab-chart-box">
          <ResponsiveContainer width="100%" height={270}>
            <BarChart data={chartRows} margin={{ top: 12, right: 20, left: 4, bottom: 26 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.08)" />
              <XAxis
                dataKey="label"
                stroke="#8490a8"
                tick={{ fill: '#b4bdd1', fontSize: 11 }}
                interval={0}
                angle={-15}
                textAnchor="end"
              />
              <YAxis
                stroke="#8490a8"
                tick={{ fill: '#b4bdd1', fontSize: 12 }}
                unit={` ${activeTab.unit}`}
              />
              <Tooltip
                cursor={{ fill: 'rgba(255, 255, 255, 0.055)' }}
                contentStyle={{
                  background: 'rgba(11, 15, 26, 0.96)',
                  border: '1px solid rgba(255,255,255,0.16)',
                  borderRadius: 12,
                  fontSize: 12,
                  color: '#f4f6fc',
                }}
                formatter={(value) => [
                  formatResourceValue(typeof value === 'number' ? value : null, activeTab.unit),
                  activeTab.label,
                ]}
              />
              <Bar dataKey="value" radius={[5, 5, 0, 0]} isAnimationActive={false}>
                {chartRows.map((entry) => (
                  <Cell key={entry.model} fill={entry.color} />
                ))}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </div>
      )}

      {missingModels.length > 0 && (
        <p className="lab-chart-note">
          缺少「{activeTab.label}」测量值的模型：{missingModels.join('、')}（未补零）。
        </p>
      )}
    </section>
  );
}
