import { Link } from 'react-router'
import { ArrowUpRight } from 'lucide-react'
import AppShell from '@/components/AppShell'
import Reader, { type Chapter } from '@/components/Reader'
import { CHAPTERS } from '@/content/learn'
import { INVESTMENT_METHODS } from '@/content/investmentMethods'
import './Reference.css'

const lessons: Chapter[] = CHAPTERS.map(c => ({
  id: c.id,
  title: c.title,
  category: c.tag === '方法论' ? '回测基础' : '策略研读',
  search: [c.tag, c.no, ...c.sections.flatMap(s => [s.h, ...s.paras])].join(' '),
  body: <>
    {c.sections.map(section => <section key={section.h}>
      <h3>{section.h}</h3>
      {section.paras.map((paragraph, i) => <p key={i}>{paragraph}</p>)}
    </section>)}
    <div className="guide-action">
      <Link to="/backtest">打开回测工具 <ArrowUpRight size={15}/></Link>
      <Link to="/methods">查阅 {INVESTMENT_METHODS.length} 组方法及出处 <ArrowUpRight size={15}/></Link>
    </div>
  </>,
}))

export default function Learn() {
  return <AppShell title="学习">
    <Reader chapters={lessons} label="学习章节目录" extra={<Link to="/guide">网站使用指南 <ArrowUpRight size={14}/></Link>}/>
  </AppShell>
}
