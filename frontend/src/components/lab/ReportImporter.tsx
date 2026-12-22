import { useRef, useState } from 'react';
import { AlertCircle, FileJson, FlaskConical, ShieldCheck, Upload } from 'lucide-react';
import {
  canCompareProtocols,
  parseBenchmarkReportJson,
  type BenchmarkReport,
} from '../../lab/reportSchema';

interface ReportImporterProps {
  activeReport: BenchmarkReport | null;
  onImportReport: (report: BenchmarkReport) => void;
  onLoadSynthetic: () => void;
  compact?: boolean;
}

function readFileText(file: File): Promise<string> {
  if (typeof file.text === 'function') {
    return file.text();
  }
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result ?? ''));
    reader.onerror = () => reject(new Error('File read error'));
    reader.readAsText(file);
  });
}

export function ReportImporter({
  activeReport,
  onImportReport,
  onLoadSynthetic,
  compact = false,
}: ReportImporterProps) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);
  const [loading, setLoading] = useState(false);
  const [errors, setErrors] = useState<string[]>([]);
  const [protocolWarning, setProtocolWarning] = useState<string | null>(null);
  const [pendingReport, setPendingReport] = useState<BenchmarkReport | null>(null);

  const handleFile = async (file: File | null | undefined) => {
    if (!file) return;
    setErrors([]);
    setProtocolWarning(null);
    setPendingReport(null);
    setLoading(true);

    try {
      const text = await readFileText(file);
      const result = parseBenchmarkReportJson(text);
      if (!result.ok) {
        setErrors(result.errors);
        return;
      }

      if (activeReport) {
        const check = canCompareProtocols(activeReport, result.report);
        if (!check.allowed) {
          setProtocolWarning(check.reason ?? '评估协议不一致，禁止混排比较。');
          setPendingReport(result.report);
          return;
        }
      }

      onImportReport(result.report);
    } catch {
      setErrors(['读取文件失败，请重试']);
    } finally {
      setLoading(false);
      if (inputRef.current) {
        inputRef.current.value = '';
      }
    }
  };

  return (
    <div className={`lab-importer ${compact ? 'is-compact' : ''}`}>
      <div
        className={`lab-dropzone ${dragging ? 'is-dragging' : ''}`}
        role="region"
        aria-label="导入 benchmark_report.json"
        onDragOver={(ev) => {
          ev.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={(ev) => {
          ev.preventDefault();
          setDragging(false);
          const dropped = ev.dataTransfer.files?.[0];
          void handleFile(dropped);
        }}
      >
        <input
          ref={inputRef}
          type="file"
          accept=".json,application/json"
          className="lab-file-input"
          aria-label="选择实验报告 JSON 文件"
          data-testid="lab-file-input"
          onChange={(ev) => void handleFile(ev.target.files?.[0])}
        />

        <div className="lab-dropzone-icon" aria-hidden="true">
          <FileJson size={compact ? 20 : 28} />
        </div>

        <div className="lab-dropzone-copy">
          <div className="lab-dropzone-title">
            {loading ? '正在解析并校验报告…' : '拖放或选择 benchmark_report.json'}
          </div>
          <p className="lab-dropzone-sub">
            <ShieldCheck size={12} style={{ verticalAlign: '-2px', marginRight: 4 }} />
            仅在浏览器本地解析与校验 · 不会上传至任何外部服务
          </p>
        </div>

        <div className="lab-dropzone-actions">
          <button
            type="button"
            className="accent-btn"
            disabled={loading}
            onClick={() => inputRef.current?.click()}
          >
            <Upload size={14} />
            <span>选择 JSON 文件</span>
          </button>
          <button
            type="button"
            className="icon-btn"
            disabled={loading}
            onClick={onLoadSynthetic}
          >
            <FlaskConical size={14} />
            <span>加载合成演示报告</span>
          </button>
        </div>
      </div>

      {errors.length > 0 && (
        <div className="lab-alert lab-alert--error" role="alert" data-testid="lab-import-error">
          <AlertCircle size={16} style={{ flexShrink: 0, marginTop: 2 }} />
          <div>
            <div className="lab-alert-title">报告校验失败（未加载）</div>
            <ul className="lab-error-list">
              {errors.map((err, idx) => (
                <li key={idx}>{err}</li>
              ))}
            </ul>
          </div>
        </div>
      )}

      {protocolWarning && pendingReport && (
        <div className="lab-alert lab-alert--warn" role="alert" data-testid="lab-protocol-mismatch">
          <AlertCircle size={16} style={{ flexShrink: 0, marginTop: 2 }} />
          <div style={{ flex: 1 }}>
            <div className="lab-alert-title">禁止混排不同评估协议</div>
            <p className="lab-alert-text">{protocolWarning}</p>
            <div style={{ display: 'flex', gap: 8, marginTop: 8, flexWrap: 'wrap' }}>
              <button
                type="button"
                className="accent-btn"
                onClick={() => {
                  const next = pendingReport;
                  setPendingReport(null);
                  setProtocolWarning(null);
                  onImportReport(next);
                }}
              >
                替换当前报告
              </button>
              <button
                type="button"
                className="icon-btn"
                onClick={() => {
                  setPendingReport(null);
                  setProtocolWarning(null);
                }}
              >
                取消并保留当前报告
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
