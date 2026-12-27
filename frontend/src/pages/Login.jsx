import { Button, Card, Center, PasswordInput, Stack, Text, TextInput, Title } from '@mantine/core'
import { useState } from 'react'
import { call } from '../api'
import { Problem } from '../ui'

export default function Login({ onDone }) {
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const submit = (e) => {
    e.preventDefault()
    const form = new FormData(e.target)
    setBusy(true)
    call('/console/login', { username: form.get('u'), password: form.get('p') })
      .then(onDone).catch((x) => setError(x.message)).finally(() => setBusy(false))
  }
  return (
    <Center mih="100vh" p="md" className="login">
      <Card radius="lg" padding="xl" w="100%" maw={380} shadow="xl">
        <Title order={2}>Dellivery</Title>
        <Text c="dimmed" size="sm" mb="lg">NDR Rescue operations console</Text>
        <Problem error={error} />
        <form onSubmit={submit}>
          <Stack>
            <TextInput name="u" label="Username" defaultValue="ops" autoComplete="username" />
            <PasswordInput name="p" label="Password" autoComplete="current-password" />
            <Button type="submit" loading={busy}>Log in</Button>
          </Stack>
        </form>
      </Card>
    </Center>
  )
}
