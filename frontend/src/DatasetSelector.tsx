import { useEffect, useRef, useState } from 'react';
import { Database, LoaderCircle } from 'lucide-react';
import { applyDatasetPage, datasetRequestUrl, failDatasetPage, initialDatasetState, switchDatasetSource, DATASET_ERROR_STALE, type DatasetPageState } from './datasetPage';

export default function DatasetSelector({ environmentId, selected, disabled, onChange, scope }: {
  environmentId: string | null; selected: string[]; disabled: boolean; onChange: (ids: string[]) => void; scope?:string;
}) {
  const [source,setSource]=useState<'console'|'service'>('console');
  const [state, setState] = useState<DatasetPageState>(() => initialDatasetState('console', environmentId || ''));
  const [loading, setLoading] = useState(false);
  const requestRef = useRef(0);
  const datasets = state.datasets;
  const page = state.page;
  const hasMore = state.hasMore;
  const stale = state.stale;
  const error = state.error || (stale ? DATASET_ERROR_STALE : '');
  useEffect(() => {
    requestRef.current++;
    setState(initialDatasetState(source, environmentId || ''));
    setLoading(false);
  }, [environmentId]);
  const load = async (nextPage: number) => {
    if (!environmentId) return;
    const request = { environmentId, source, page: nextPage };
    const token = ++requestRef.current;
    setLoading(true);
    try {
      const response = await fetch(datasetRequestUrl(import.meta.env.VITE_API_BASE || '/api', request));
      if (!response.ok) {
        const body = await response.json().catch(() => ({}));
        throw Error(typeof body.detail === 'string' ? body.detail : `知识库读取失败（HTTP ${response.status}）。`);
      }
      const body = await response.json().catch(() => null);
      if (requestRef.current !== token) return;
      setState(previous => applyDatasetPage(previous, request, body));
    } catch (e) {
      if (requestRef.current !== token) return;
      setState(previous => failDatasetPage(previous, e instanceof Error ? e.message : '无法读取知识库目录。'));
    }
    finally { if (requestRef.current === token) setLoading(false); }
  };
  return <section className="dataset-selector">
    <label className="field"><span>知识库目录认证方式</span><select aria-label="知识库目录认证方式" value={source} disabled={disabled||loading} onChange={e=>{const next=e.target.value as 'console'|'service';setSource(next);requestRef.current++;setState(previous=>switchDatasetSource(previous,next))}}><option value="console">使用 Dify 管理连接</option><option value="service">使用知识库 API Key</option></select></label>
    <button className="secondary full" disabled={!environmentId || disabled || loading} onClick={() => void load(1)}>{loading ? <LoaderCircle className="spin" size={14}/> : <Database size={14}/>}读取真实知识库目录</button>
    <p className="hint">管理连接可读取当前账号有权查看的库；知识库 API Key 按它自己的权限读取，限定指定库的 Key 可能无法列举全局目录。此入口仅查询与选择已有库，不创建或上传资料；无法列举时可手填已确认的 ID。</p>
    {error && <div className="alert error" role="alert">{error}</div>}
    {page > 0 && <><div className="listhead"><b>{scope?`${scope} 检索知识库`:'默认检索知识库'}</b><small>已读取 {datasets.length} 个</small></div>
      {stale && <p className="hint">目录已失效，请重新读取第 1 页；原有选择与手填内容未修改。</p>}
      {!datasets.length && <div className="empty-small bordered">当前目录为空。已填写的 ID 保留，请核对库是否存在及访问权限。</div>}
      <div className="dataset-list">{datasets.map(d => <label key={d.id} className="dataset-option"><input type="checkbox" disabled={disabled || loading || stale} checked={selected.includes(d.id)} onChange={e => onChange(e.target.checked ? [...new Set([...selected, d.id])] : selected.filter(id => id !== d.id))}/><span><b>{d.name || '未命名知识库'}</b><small>{d.id}{typeof d.document_count === 'number' ? ` · ${d.document_count} 份文档` : ''}</small>{d.description && <small>{d.description}</small>}</span></label>)}</div>
      {hasMore && <button className="secondary full" disabled={disabled || loading || stale} onClick={() => void load(page + 1)}>加载下一页知识库</button>}
      <p className="hint">{scope?'选择只填写当前节点的流程草稿，尚未保存、确认或执行。':'选择会修改任务的默认检索配置，需要保存并确认。流程节点若单独指定知识库 ID，还需在流程计划中同步复核。'}</p>
    </>}
  </section>;
}
