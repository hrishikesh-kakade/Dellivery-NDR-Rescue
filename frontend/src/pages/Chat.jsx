import { Card, Center, Text, Title } from '@mantine/core'
import { call, fail, useApi } from '../api'
import { Composer, Messages } from '../conversation'
import { Problem } from '../ui'

export default function Chat({ token }) {
  const chat = useApi('/chat/' + token, 5000)
  const send = (text) => call('/chat/' + token, { text, id: crypto.randomUUID() }).then(chat.reload).catch((e) => { fail(e); return false })
  return (
    <Center mih="100vh" p="sm">
      <Card withBorder radius="lg" padding="lg" w="100%" maw={520}>
        <Title order={3}>Delivery help</Title>
        <Text size="xs" c="dimmed" mb="sm">Web chat. This is not WhatsApp.</Text>
        <Problem error={chat.error} />
        <Messages messages={chat.data?.messages || []} height="60vh" mine="in" />
        <Composer onSend={send} placeholder="Type your reply" />
      </Card>
    </Center>
  )
}
