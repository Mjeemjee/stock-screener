import { useEffect, useRef, useState, type ReactNode } from 'react'
import { Link, useLocation, useSearchParams } from 'react-router'
import { ChevronLeft, ChevronRight, List, Search, X } from 'lucide-react'
import DeskDialog from '@/components/DeskDialog'

export type Chapter = {
  id: string
  title: string
  category: string
  search?: string
  body: ReactNode
}

export default function Reader({ chapters, label, extra }: {
  chapters: Chapter[]
  label: string
  extra?: ReactNode
}) {
  const [params] = useSearchParams()
  const { pathname, hash } = useLocation()
  const key = params.get('chapter') ?? hash.slice(1)
  const [query, setQuery] = useState('')
  const [open, setOpen] = useState(false)
  const at = Math.max(0, chapters.findIndex(chapter => chapter.id === key))
  const current = chapters[at]
  const filtered = chapters.filter(c =>
    [c.title, c.category, c.search].join(' ').toLocaleLowerCase().includes(query.trim().toLocaleLowerCase()))
  const anchor = useRef<HTMLElement>(null)
  const jump = (chapter: Chapter) => pathname + '?chapter=' + encodeURIComponent(chapter.id)
  useEffect(() => {
    setOpen(false)
    window.scrollTo(0, 0)
    if (key) anchor.current?.focus({ preventScroll: true })
  }, [key])
  const catalog = <nav className="guide-catalog" aria-label={label}>
    <div className="guide-search">
      <Search size={16} aria-hidden="true"/>
      <input aria-label="搜索目录" autoComplete="off" value={query} placeholder="搜索目录或关键词" onChange={e => setQuery(e.target.value)} />
      {query && <button type="button" aria-label="清空目录搜索" onClick={() => setQuery('')}><X size={15}/></button>}
    </div>
    <div className="guide-entries">
      {filtered.map((chapter, i) => <div key={chapter.id}>
        {chapter.category !== filtered[i-1]?.category && <h3>{chapter.category}</h3>}
        <Link to={jump(chapter)} aria-current={chapter.id === current.id ? 'page' : undefined} onClick={() => setOpen(false)}>
          {chapter.title}<ChevronRight size={14} aria-hidden="true"/>
        </Link>
      </div>)}
      {!filtered.length && <p role="status">没有匹配章节。</p>}
    </div>
    {extra && <div className="guide-extra">{extra}</div>}
  </nav>
  return <div className="guide-layout">
    <aside>{catalog}</aside>
    <button type="button" className="guide-index" onClick={() => setOpen(true)}>
      <List size={17}/>{label}<span>{at+1} / {chapters.length}</span></button>
    {open && <DeskDialog title={label} onClose={() => setOpen(false)} className="guide-mobile">{catalog}</DeskDialog>}
    <article className="guide-copy" key={current.id} id={current.id} tabIndex={-1} ref={anchor}>
      <header><span>{current.category}</span><small>{String(at + 1).padStart(2,'0')} / {chapters.length}</small></header>
      <h2>{current.title}</h2>
      {key && current.id !== key && <p role="status">未找到指定章节，已打开目录第一篇。</p>}
      {current.body}
      <nav className="guide-next" aria-label="切换章节">
        {at > 0 && <Link to={jump(chapters[at-1])}><ChevronLeft size={16}/><span><small>上一篇</small>{chapters[at-1].title}</span></Link>}
        {at < chapters.length - 1 && <Link to={jump(chapters[at+1])}><span><small>下一篇</small>{chapters[at+1].title}</span><ChevronRight size={16}/></Link>}
      </nav>
    </article>
  </div>
}
