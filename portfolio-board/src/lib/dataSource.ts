/** 数据源解析器：为本机全天候部署预留的取数抽象。
 *
 * 默认行为与现状一致：相对路径 ./data（GitHub Pages 或本机静态服务同构，
 * 数据随站点一起部署，无任何配置）。
 *
 * 当站点需要读取「另一台全天候机器」上的新鲜数据（Futu OpenD 常驻刷新）时，
 * 用 URL 查询参数指定数据源，选择会持久化到 localStorage：
 *   ?data=http://192.168.1.10:8080/data   → 改从该地址取数
 *   ?data=local                           → 恢复默认（随站点部署的数据）
 *
 * 全天候本机的标准拓扑（详见「指南」页）：
 *   Futu OpenD 常驻 → refresh_data.py 定时刷新 → 本机静态服务（数据目录）
 *   → 手机/其他设备经局域网访问站点，再以 ?data= 指向该数据目录。
 */

const STORAGE_KEY = 'pb.dataBase'
const DEFAULT_BASE = './data'

/** 查询参数与旧版持久化值共用同一套校验，先拒绝 URL 解析器可能忽略的控制字符。 */
export function sanitizeDataBase(raw: unknown): string | null {
  if (typeof raw !== 'string' || /[\p{Cc}\u2028\u2029\\]/u.test(raw)) return null
  const base = raw.trim()
  if (base === 'local') return base
  try {
    if (base.startsWith('./')) {
      const path = decodeURIComponent(base)
      if (path.startsWith('.//') || path.includes('..') || /[\p{Cc}\u2028\u2029\\?#]/u.test(path)) return null
      const normalized = base.replace(/\/+$/, '')
      return normalized === '.' ? './' : normalized
    }
    // 要求显式的主机段，拒绝 URL 构造器会自动修复的空主机和空凭据。
    if (!/^https?:\/\/[^@/?#]+(?:[/?#]|$)/i.test(base) || /\s|%(?![\da-f]{2})/i.test(base)) return null
    const url = new URL(base)
    if (url.username || url.password || !url.hostname) return null
    return url.origin + url.pathname.replace(/\/+$/, '') + url.search + url.hash
  } catch {
    return null
  }
}

export function applyDataOverride(search: string, storage: Pick<Storage, 'setItem' | 'removeItem'>): void {
  const base = sanitizeDataBase(new URLSearchParams(search).get('data'))
  if (!base) return
  try {
    if (base === 'local') storage.removeItem(STORAGE_KEY)
    else storage.setItem(STORAGE_KEY, base)
  } catch {
    /* 浏览器可能禁止写入 */
  }
}

// 访问 window.localStorage 本身也可能抛出异常。
try {
  if (typeof window !== 'undefined') applyDataOverride(window.location.search, window.localStorage)
} catch { /* 使用随站数据 */ }

export function resetDataBase(): void {
  try { window.localStorage.removeItem(STORAGE_KEY) } catch { /* 存储不可用 */ }
}

export function currentDataBase(): string {
  try {
    const base = sanitizeDataBase(window.localStorage.getItem(STORAGE_KEY))
    return base && base !== 'local' ? base : DEFAULT_BASE
  } catch {
    return DEFAULT_BASE
  }
}

/** 由数据相对路径（如 'history/us.json'）得到完整取数地址 */
export function dataUrl(rel: string): string {
  const base = currentDataBase()
  const suffix = base.search(/[?#]/)
  const path = rel.replace(/^\/+/, '')
  if (base === './') return base + path
  return suffix < 0 ? `${base}/${path}` : `${base.slice(0, suffix)}/${path}${base.slice(suffix)}`
}

/** 是否正在使用外部数据源（非随站部署） */
export function usingExternalData(): boolean {
  return currentDataBase() !== DEFAULT_BASE
}
