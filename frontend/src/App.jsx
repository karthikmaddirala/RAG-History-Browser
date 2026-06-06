import { useState, useRef, useEffect } from 'react'
import { motion, AnimatePresence } from 'framer-motion'
import ReactMarkdown from 'react-markdown'
import {
  Brain, SendHorizontal, Plus, Search,
  Video, GitBranch, BookOpen, Clock
} from 'lucide-react'

/* ── Suggestion data ─────────────────────────────────────────────────────── */
const SUGGESTIONS = [
  { icon: Video,      color: '#f472b6', label: 'YouTube videos I watched yesterday' },
  { icon: Search,     color: '#60a5fa', label: 'What did I search on Google last week?' },
  { icon: GitBranch,  color: '#a78bfa', label: 'GitHub repos I visited recently' },
  { icon: BookOpen,   color: '#34d399', label: 'AI engineering articles I read' },
]

/* ── Animated background orbs ───────────────────────────────────────────── */
/* Seeded pseudo-random so particles are stable across renders */
function seededRand(seed) {
  const x = Math.sin(seed + 1) * 10000
  return x - Math.floor(x)
}

const PARTICLES = Array.from({ length: 28 }, (_, i) => ({
  id: i,
  x: seededRand(i * 3) * 100,          // % across screen
  startY: 90 + seededRand(i * 7) * 20, // start below fold
  size: 1.5 + seededRand(i * 11) * 3,
  dur: 8 + seededRand(i * 5) * 14,
  delay: seededRand(i * 13) * 12,
  drift: (seededRand(i * 17) - 0.5) * 120, // horizontal drift
  opacity: 0.25 + seededRand(i * 19) * 0.5,
  color: i % 3 === 0 ? '#fb923c' : i % 3 === 1 ? '#f59e0b' : '#fcd34d',
}))

function AnimatedBackground() {
  return (
    <div style={{ position: 'fixed', inset: 0, pointerEvents: 'none', zIndex: 0, overflow: 'hidden' }}>
      {PARTICLES.map(p => (
        <motion.div
          key={p.id}
          style={{
            position: 'absolute',
            left: `${p.x}%`,
            width: p.size,
            height: p.size,
            borderRadius: '50%',
            background: p.color,
            boxShadow: `0 0 ${p.size * 3}px ${p.color}`,
          }}
          initial={{ y: `${p.startY}vh`, x: 0, opacity: 0 }}
          animate={{
            y: [
              `${p.startY}vh`,
              `${p.startY - 50}vh`,
              `${p.startY - 110}vh`,
            ],
            x: [0, p.drift * 0.5, p.drift],
            opacity: [0, p.opacity, p.opacity * 0.8, 0],
          }}
          transition={{
            duration: p.dur,
            repeat: Infinity,
            delay: p.delay,
            ease: 'linear',
            times: [0, 0.3, 1],
          }}
        />
      ))}
    </div>
  )
}

/* ── Typing indicator ────────────────────────────────────────────────────── */
function TypingIndicator() {
  return (
    <div style={{ display: 'flex', gap: 4, padding: '4px 2px', alignItems: 'center' }}>
      {[0, 1, 2].map(i => (
        <motion.span key={i}
          style={{ display: 'block', width: 6, height: 6, borderRadius: '50%', background: 'rgba(255,255,255,0.3)' }}
          animate={{ y: [0, -5, 0], opacity: [0.4, 1, 0.4] }}
          transition={{ duration: 0.9, repeat: Infinity, delay: i * 0.15, ease: 'easeInOut' }}
        />
      ))}
    </div>
  )
}

/* ── Message bubble ──────────────────────────────────────────────────────── */
function Message({ role, content, isNew }) {
  const isUser = role === 'user'

  return (
    <motion.div
      initial={isNew ? { opacity: 0, y: 10 } : false}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.25, ease: [0.22, 1, 0.36, 1] }}
      style={{ display: 'flex', flexDirection: isUser ? 'row-reverse' : 'row', gap: 12, padding: '0 4px' }}
    >
      {/* Avatar */}
      {!isUser && (
        <div style={{
          flexShrink: 0, width: 30, height: 30, borderRadius: 10,
          background: 'linear-gradient(135deg,#f59e0b,#ea580c)',
          display: 'flex', alignItems: 'center', justifyContent: 'center',
          marginTop: 2, boxShadow: '0 2px 10px rgba(245,158,11,0.3)'
        }}>
          <Brain size={15} color="#fff" />
        </div>
      )}

      {/* Bubble */}
      <div style={{
        maxWidth: isUser ? '72%' : 'calc(100% - 42px)',
        ...(isUser ? {
          padding: '11px 18px',
          background: 'linear-gradient(135deg,#f59e0b,#ea580c)',
          borderRadius: '20px 4px 20px 20px',
          fontSize: 15, lineHeight: 1.6, color: '#fff',
          fontWeight: 450,
          boxShadow: '0 2px 16px rgba(245,158,11,0.25)',
          whiteSpace: 'pre-wrap', wordBreak: 'break-word'
        } : {
          paddingTop: 2, fontSize: 15,
          lineHeight: 1.8, color: '#d4d4d8',
          wordBreak: 'break-word'
        })
      }}>
        {isUser
          ? content
          : content
            ? <div className="prose-custom"><ReactMarkdown>{content}</ReactMarkdown></div>
            : <TypingIndicator />
        }
      </div>
    </motion.div>
  )
}

/* ── Input component ─────────────────────────────────────────────────────── */
function ChatInput({ value, onChange, onKeyDown, onSubmit, inputRef, loading }) {
  const [focused, setFocused] = useState(false)
  const canSend = value.trim() && !loading

  return (
    <motion.div
      animate={{
        borderColor: focused ? 'rgba(245,158,11,0.55)' : 'rgba(255,255,255,0.1)',
        boxShadow: focused
          ? '0 0 0 3px rgba(245,158,11,0.09), 0 4px 24px rgba(0,0,0,0.4)'
          : '0 4px 24px rgba(0,0,0,0.3)'
      }}
      transition={{ duration: 0.18 }}
      style={{
        borderRadius: 18, border: '1px solid rgba(255,255,255,0.1)',
        background: '#141414', overflow: 'hidden'
      }}
    >
      <textarea
        ref={inputRef}
        value={value}
        onChange={onChange}
        onKeyDown={onKeyDown}
        onFocus={() => setFocused(true)}
        onBlur={() => setFocused(false)}
        placeholder="Ask about your browsing history…"
        rows={1}
        style={{
          display: 'block', width: '100%', background: 'transparent',
          border: 'none', outline: 'none', resize: 'none',
          padding: '14px 18px 4px', fontSize: 14.5,
          lineHeight: 1.6, color: '#f5f5f5',
          fontFamily: 'inherit', minHeight: 22, maxHeight: 160
        }}
      />
      <div style={{
        display: 'flex', alignItems: 'center',
        justifyContent: 'space-between', padding: '6px 10px 10px'
      }}>
        <span style={{ fontSize: 11, color: 'rgba(255,255,255,0.18)', userSelect: 'none' }}>
          Enter to send · Shift+Enter for new line
        </span>
        <motion.button
          onClick={onSubmit}
          disabled={!canSend}
          whileHover={canSend ? { scale: 1.07 } : {}}
          whileTap={canSend ? { scale: 0.93 } : {}}
          style={{
            width: 34, height: 34, borderRadius: 10, border: 'none',
            cursor: canSend ? 'pointer' : 'not-allowed',
            display: 'flex', alignItems: 'center', justifyContent: 'center',
            background: canSend
              ? 'linear-gradient(135deg,#f59e0b,#ea580c)'
              : 'rgba(255,255,255,0.07)',
            boxShadow: canSend ? '0 2px 12px rgba(245,158,11,0.35)' : 'none',
            transition: 'background 0.15s, box-shadow 0.15s'
          }}
        >
          <SendHorizontal size={15} color={canSend ? '#fff' : 'rgba(255,255,255,0.25)'} />
        </motion.button>
      </div>
    </motion.div>
  )
}

/* ── Empty / Hero state ──────────────────────────────────────────────────── */
function EmptyState({ onSend, inputValue, onInputChange, onKeyDown, inputRef, loading }) {
  return (
    <div style={{
      flex: 1, display: 'flex', flexDirection: 'column',
      alignItems: 'center', justifyContent: 'center',
      padding: '0 24px 24px', position: 'relative', overflow: 'hidden'
    }}>
      {/* Subtle background glow */}
      <div style={{
        position: 'absolute', top: '30%', left: '50%',
        transform: 'translate(-50%,-50%)',
        width: 500, height: 500, borderRadius: '50%', pointerEvents: 'none',
        background: 'radial-gradient(circle, rgba(245,158,11,0.07) 0%, transparent 70%)'
      }} />

      <div style={{ position: 'relative', zIndex: 1, width: '100%', maxWidth: 540 }}>

        {/* Logo */}
        <motion.div
          initial={{ scale: 0.8, opacity: 0 }} animate={{ scale: 1, opacity: 1 }}
          transition={{ duration: 0.5, ease: [0.22, 1, 0.36, 1] }}
          style={{ display: 'flex', justifyContent: 'center', marginBottom: 20 }}
        >
          <div style={{
            width: 58, height: 58, borderRadius: 20,
            background: 'linear-gradient(135deg,#f59e0b,#ea580c)',
            display: 'flex', alignItems: 'center', justifyContent: 'center',
            boxShadow: '0 8px 32px rgba(245,158,11,0.35), 0 0 0 1px rgba(245,158,11,0.2)'
          }}>
            <Brain size={26} color="#fff" />
          </div>
        </motion.div>

        {/* Title */}
        <motion.div
          initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }}
          transition={{ delay: 0.1, duration: 0.4 }}
          style={{ textAlign: 'center', marginBottom: 24 }}
        >
          <h1 style={{
            fontSize: 32, fontWeight: 700, letterSpacing: '-0.6px',
            marginBottom: 8, lineHeight: 1.2
          }}>
            What did you{' '}
            <span style={{
              background: 'linear-gradient(135deg,#f59e0b,#fb923c)',
              WebkitBackgroundClip: 'text', WebkitTextFillColor: 'transparent'
            }}>browse?</span>
          </h1>
          <p style={{ fontSize: 14, color: 'rgba(255,255,255,0.38)', lineHeight: 1.7 }}>
            Ask anything about your Chrome history —<br />
            videos, searches, articles, sites.
          </p>
        </motion.div>

        {/* Suggestion grid — glassmorphism cards */}
        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12, marginBottom: 16 }}>
          {SUGGESTIONS.map((s, i) => {
            const Icon = s.icon
            return (
              <motion.button
                key={s.label}
                onClick={() => onSend(s.label)}
                initial={{ opacity: 0, y: 16, scale: 0.96 }}
                animate={{ opacity: 1, y: 0, scale: 1 }}
                transition={{ delay: 0.15 + i * 0.08, duration: 0.4, ease: [0.22,1,0.36,1] }}
                whileHover={{ y: -3, boxShadow: `0 8px 32px ${s.color}22, 0 0 0 1px ${s.color}40` }}
                whileTap={{ scale: 0.97 }}
                style={{
                  display: 'flex', flexDirection: 'column', alignItems: 'flex-start',
                  gap: 12, padding: '16px 16px', borderRadius: 16, cursor: 'pointer',
                  background: `linear-gradient(135deg, ${s.color}0d 0%, rgba(255,255,255,0.03) 100%)`,
                  border: `1px solid ${s.color}25`,
                  textAlign: 'left', backdropFilter: 'blur(16px)',
                  boxShadow: `0 4px 16px rgba(0,0,0,0.2)`,
                  transition: 'box-shadow 0.2s',
                }}
              >
                {/* Icon badge */}
                <div style={{
                  width: 36, height: 36, borderRadius: 10,
                  background: `linear-gradient(135deg, ${s.color}25, ${s.color}10)`,
                  border: `1px solid ${s.color}35`,
                  display: 'flex', alignItems: 'center', justifyContent: 'center',
                  boxShadow: `0 2px 8px ${s.color}20`,
                }}>
                  <Icon size={16} color={s.color} />
                </div>
                <span style={{
                  fontSize: 13, color: 'rgba(255,255,255,0.65)',
                  lineHeight: 1.5, fontWeight: 450
                }}>
                  {s.label}
                </span>
              </motion.button>
            )
          })}
        </div>

        {/* Input */}
        <ChatInput
          value={inputValue} onChange={onInputChange} onKeyDown={onKeyDown}
          onSubmit={() => onSend()} inputRef={inputRef} loading={loading}
        />
      </div>
    </div>
  )
}

/* ── Main App ────────────────────────────────────────────────────────────── */
export default function App() {
  const [messages, setMessages] = useState([])
  const [newIdx, setNewIdx]     = useState(null)
  const [input, setInput]       = useState('')
  const [loading, setLoading]   = useState(false)
  const [online, setOnline]     = useState(null)
  const bottomRef   = useRef(null)
  const textareaRef = useRef(null)

  useEffect(() => {
    fetch('/chat', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ query: 'ping' }) })
      .then(() => setOnline(true)).catch(() => setOnline(false))
  }, [])

  useEffect(() => { bottomRef.current?.scrollIntoView({ behavior: 'smooth' }) }, [messages, loading])

  useEffect(() => {
    if (!textareaRef.current) return
    textareaRef.current.style.height = 'auto'
    textareaRef.current.style.height = Math.min(textareaRef.current.scrollHeight, 160) + 'px'
  }, [input])

  const handleKeyDown = (e) => {
    if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send() }
  }

  const send = async (q) => {
    const query = (q ?? input).trim()
    if (!query || loading) return
    setInput('')
    const history = messages
    setMessages(p => { setNewIdx(p.length); return [...p, { role: 'user', content: query }] })
    setLoading(true)
    setMessages(p => { setNewIdx(p.length); return [...p, { role: 'assistant', content: '' }] })

    try {
      const res = await fetch('/chat', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ query, history }),
      })
      const reader = res.body.getReader()
      const dec = new TextDecoder()
      let buf = ''

      while (true) {
        const { done, value } = await reader.read()
        if (done) break
        buf += dec.decode(value, { stream: true })
        const lines = buf.split('\n'); buf = lines.pop()
        for (const ln of lines) {
          if (!ln.trim()) continue
          const obj = JSON.parse(ln)
          if (obj.token !== undefined) {
            setLoading(false)
            setMessages(p => {
              const n = [...p]
              n[n.length - 1] = { role: 'assistant', content: n[n.length - 1].content + obj.token }
              return n
            })
          }
        }
      }
      setMessages(p => {
        const last = p[p.length - 1]
        if (last?.role === 'assistant' && !last.content) {
          const n = [...p]
          n[n.length - 1] = { role: 'assistant', content: "I couldn't find anything relevant in your browsing history for that." }
          return n
        }
        return p
      })
      setOnline(true)
    } catch {
      setMessages(p => {
        const n = [...p]
        n[n.length - 1] = { role: 'assistant', content: 'Cannot reach the backend. Make sure the server is running on port 8000.' }
        return n
      })
      setOnline(false)
    } finally { setLoading(false) }
  }

  const isEmpty = messages.length === 0

  return (
    <div style={{
      display: 'flex', flexDirection: 'column', height: '100%',
      background: '#0d0d0f', fontFamily: "'Inter', system-ui, sans-serif",
      color: '#f5f5f5', overflow: 'hidden', position: 'relative'
    }}>
      <AnimatedBackground />

      {/* ── Header ─────────────────────────────────────────────────────── */}
      <header style={{
        flexShrink: 0, display: 'flex', alignItems: 'center',
        justifyContent: 'space-between',
        padding: '0 20px', height: 52,
        borderBottom: '1px solid rgba(255,255,255,0.07)',
        background: 'rgba(13,13,15,0.8)', backdropFilter: 'blur(20px)',
        position: 'relative', zIndex: 10
      }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
          <div style={{
            width: 30, height: 30, borderRadius: 9,
            background: 'linear-gradient(135deg,#f59e0b,#ea580c)',
            display: 'flex', alignItems: 'center', justifyContent: 'center',
            boxShadow: '0 2px 10px rgba(245,158,11,0.35)'
          }}>
            <Brain size={15} color="#fff" />
          </div>
          <span style={{ fontSize: 14, fontWeight: 600, letterSpacing: '-0.2px' }}>History RAG</span>
          <span style={{ color: 'rgba(255,255,255,0.18)', fontSize: 13, margin: '0 2px' }}>·</span>
          <span style={{ fontSize: 12, color: 'rgba(255,255,255,0.28)' }}>Personal browsing assistant</span>
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          <AnimatePresence>
            {!isEmpty && (
              <motion.button
                key="newchat"
                initial={{ opacity: 0, x: 8 }} animate={{ opacity: 1, x: 0 }} exit={{ opacity: 0, x: 8 }}
                onClick={() => { setMessages([]); setNewIdx(null) }}
                whileHover={{ background: 'rgba(255,255,255,0.07)' }}
                style={{
                  display: 'flex', alignItems: 'center', gap: 6,
                  padding: '5px 12px', borderRadius: 8, fontSize: 12, fontWeight: 500,
                  color: 'rgba(255,255,255,0.4)', background: 'transparent',
                  border: '1px solid rgba(255,255,255,0.1)', cursor: 'pointer'
                }}
              >
                <Plus size={12} /> New chat
              </motion.button>
            )}
          </AnimatePresence>

          {/* Status */}
          <div style={{
            display: 'flex', alignItems: 'center', gap: 6,
            fontSize: 12, color: 'rgba(255,255,255,0.28)'
          }}>
            <span style={{ position: 'relative', display: 'inline-flex', width: 8, height: 8 }}>
              {online === true && (
                <motion.span
                  animate={{ scale: [1, 2.2, 1], opacity: [0.7, 0, 0.7] }}
                  transition={{ duration: 1.8, repeat: Infinity, ease: 'easeInOut' }}
                  style={{
                    position: 'absolute', inset: 0, borderRadius: '50%',
                    background: '#22c55e'
                  }}
                />
              )}
              <span style={{
                position: 'relative', display: 'inline-flex',
                width: 8, height: 8, borderRadius: '50%',
                background: online === true ? '#22c55e' : online === false ? '#ef4444' : 'rgba(255,255,255,0.2)'
              }} />
            </span>
            {online === true ? 'Connected' : online === false ? 'Offline' : 'Connecting'}
          </div>
        </div>
      </header>

      {/* ── Body ───────────────────────────────────────────────────────── */}
      <div style={{ flex: 1, overflow: 'hidden', display: 'flex', flexDirection: 'column', position: 'relative', zIndex: 1 }}>
        <AnimatePresence mode="wait">
          {isEmpty ? (
            <motion.div key="empty"
              initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}
              transition={{ duration: 0.2 }}
              style={{ flex: 1, display: 'flex', flexDirection: 'column' }}
            >
              <EmptyState
                onSend={send}
                inputValue={input}
                onInputChange={e => setInput(e.target.value)}
                onKeyDown={handleKeyDown}
                inputRef={textareaRef}
                loading={loading}
              />
            </motion.div>
          ) : (
            <motion.div key="chat"
              initial={{ opacity: 0 }} animate={{ opacity: 1 }}
              transition={{ duration: 0.2 }}
              style={{ flex: 1, display: 'flex', flexDirection: 'column', overflow: 'hidden' }}
            >
              {/* Messages */}
              <div style={{ flex: 1, overflowY: 'auto', scrollbarWidth: 'thin', scrollbarColor: 'rgba(255,255,255,0.06) transparent' }}>
                <div style={{
                  maxWidth: 720, margin: '0 auto',
                  padding: '32px 24px 16px', display: 'flex', flexDirection: 'column', gap: 28
                }}>
                  {messages.map((m, i) => (
                    <Message key={i} role={m.role} content={m.content} isNew={i === newIdx} />
                  ))}
                  <div ref={bottomRef} />
                </div>
              </div>

              {/* Input */}
              <div style={{
                flexShrink: 0, padding: '12px 20px 18px',
                borderTop: '1px solid rgba(255,255,255,0.06)'
              }}>
                <div style={{ maxWidth: 680, margin: '0 auto' }}>
                  <ChatInput
                    value={input}
                    onChange={e => setInput(e.target.value)}
                    onKeyDown={handleKeyDown}
                    onSubmit={send}
                    inputRef={textareaRef}
                    loading={loading}
                  />
                </div>
              </div>
            </motion.div>
          )}
        </AnimatePresence>
      </div>
    </div>
  )
}
