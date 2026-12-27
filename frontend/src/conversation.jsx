import { ActionIcon, Group, ScrollArea, TextInput } from '@mantine/core'
import { IconCreditCard, IconSend } from '@tabler/icons-react'
import { useEffect, useRef, useState } from 'react'
import { Empty } from './ui'

const WHO = { customer: 'Customer', agent: 'Assistant', human: 'Operator' }

const URLS = /(https?:\/\/[^\s<>"']+[^\s<>"'.,;:!?)\]।])/

const PayLink = ({ url }) => (
  <a className="paylink" href={url} target="_blank" rel="noopener noreferrer">
    <IconCreditCard size={18} aria-hidden="true" />
    <span><b>Open payment link</b><span>{url}</span></span>
  </a>
)

// Only links we sent are made clickable; a customer's link stays plain text.
const body = (m) => (m.author === 'customer' ? m.text
  : m.text.split(URLS).map((part, i) => (i % 2 ? <PayLink key={i} url={part} /> : part)))

// React escapes all text, so a customer message cannot inject markup.
export function Messages({ messages, height, mine = 'out', paymentLink }) {
  const view = useRef(null)
  const unsent = paymentLink && !messages.some((m) => m.author !== 'customer' && m.text.includes(paymentLink))
  useEffect(() => { view.current?.scrollTo({ top: view.current.scrollHeight }) }, [messages.length, unsent])
  return (
    <ScrollArea h={height} viewportRef={view} type="auto">
      {!messages.length && <Empty title="No messages yet" note="The conversation appears here." />}
      {messages.map((m) => (
        <div key={m.id} className={`bubble ${m.direction === mine ? 'right' : 'left'} ${m.author}`}>
          <small>{WHO[m.author] || m.author}{m.sent_at && ` · ${new Date(m.sent_at).toLocaleTimeString('en-IN', { hour: 'numeric', minute: '2-digit' })}`}</small>
          {body(m)}
        </div>
      ))}
      {unsent && (
        <div className="bubble right system">
          <small>From the TMS record. This link was not sent as a chat message.</small>
          <PayLink url={paymentLink} />
        </div>
      )}
    </ScrollArea>
  )
}

export function Composer({ onSend, placeholder, onDraft }) {
  const [text, setText] = useState('')
  useEffect(() => { onDraft?.(!!text) }, [text, onDraft])
  const [busy, setBusy] = useState(false)
  const submit = async (e) => {
    e.preventDefault()
    if (!text.trim() || busy) return
    setBusy(true)
    const sent = await onSend(text)
    if (sent !== false) setText('')
    setBusy(false)
  }
  return (
    <form onSubmit={submit}>
      <Group gap="xs" wrap="nowrap" mt="sm">
        <TextInput flex={1} value={text} maxLength={1000} onChange={(e) => setText(e.target.value)} placeholder={placeholder} aria-label={placeholder} />
        <ActionIcon type="submit" size="lg" loading={busy} aria-label="Send"><IconSend size={18} /></ActionIcon>
      </Group>
    </form>
  )
}
