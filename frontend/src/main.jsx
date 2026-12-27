import '@mantine/core/styles.css'
import '@mantine/notifications/styles.css'
import './style.css'
import { AppShell, Avatar, Badge, Burger, createTheme, Drawer, Group, MantineProvider, Menu, Modal, NavLink, PasswordInput, Button, Stack, Text, Tooltip, UnstyledButton } from '@mantine/core'
import { useDisclosure } from '@mantine/hooks'
import { Notifications } from '@mantine/notifications'
import { IconAlertTriangle, IconChartBar, IconHelp, IconKey, IconLayoutDashboard, IconLogout, IconMessages, IconSettings, IconTruckDelivery } from '@tabler/icons-react'
import { StrictMode, useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { call, fail, toast, useApi } from './api'
import Analytics from './pages/Analytics'
import Attention from './pages/Attention'
import CaseDetail from './pages/CaseDetail'
import Cases from './pages/Cases'
import Chat from './pages/Chat'
import Controls from './pages/Controls'
import Dashboard from './pages/Dashboard'
import Help from './pages/Help'
import Login from './pages/Login'
import { AiStatus, Problem, when } from './ui'

const AI = { active: ['teal', 'AI active'], paused: ['red', 'AI disabled'], error: ['red', 'AI error'] }
const theme = createTheme({ primaryColor: 'blue', defaultRadius: 'md', headings: { fontWeight: '800' } })
const PAGES = [
  ['', 'Dashboard', IconLayoutDashboard], ['cases', 'NDR cases', IconMessages], ['analytics', 'Analytics', IconChartBar],
  ['attention', 'Attention', IconAlertTriangle], ['controls', 'Controls', IconSettings], ['help', 'Help', IconHelp],
]

const NO_PASSWORDS = { current: '', new: '', confirm: '' }

function ChangePassword({ onClose }) {
  const [form, setForm] = useState(NO_PASSWORDS)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const field = (name) => ({ value: form[name], required: true, maxLength: 200, onChange: (e) => { setForm({ ...form, [name]: e.target.value }); setError('') } })
  const submit = async (e) => {
    e.preventDefault()
    if (form.new !== form.confirm) return setError('The new passwords do not match')
    setBusy(true)
    try {
      await call('/console/password', form)
      toast('Password changed. Use the new one at the next login.')
      onClose()
    } catch (failure) {
      setError(failure.message)
    } finally {
      setBusy(false)
    }
  }
  return (
    <Modal opened onClose={onClose} title="Change password">
      <form onSubmit={submit}>
        <Stack gap="sm">
          <Problem error={error} />
          <PasswordInput label="Current password" autoComplete="current-password" data-autofocus {...field('current')} />
          <PasswordInput label="New password" description="At least 8 characters" autoComplete="new-password" minLength={8} {...field('new')} />
          <PasswordInput label="Confirm new password" autoComplete="new-password" {...field('confirm')} />
          <Button type="submit" loading={busy}>Change password</Button>
        </Stack>
      </form>
    </Modal>
  )
}

function Profile({ onLogout }) {
  const [changing, setChanging] = useState(false)
  const me = useApi('/console/me', 300000).data
  if (!me) return null
  const name = me.name || me.username
  const initials = name.split(/[\s._-]+/).filter(Boolean).slice(0, 2).map((w) => w[0]).join('').toUpperCase()
  return (
    <>
    <Menu position="bottom-end" width={260}>
      <Menu.Target>
        <UnstyledButton aria-label="Signed-in operator"><Avatar src={me.photo} radius="xl" color="blue">{initials}</Avatar></UnstyledButton>
      </Menu.Target>
      <Menu.Dropdown>
        <div style={{ padding: '6px 12px' }}>
          <Text fw={700} size="sm">{name}</Text>
          <Text size="xs" c="dimmed">Username: {me.username}</Text>
          <Text size="xs" c="dimmed">Signed in {when(me.login_at)}</Text>
        </div>
        <Menu.Divider />
        <Menu.Item leftSection={<IconKey size={16} />} onClick={() => setChanging(true)}>Change Password</Menu.Item>
        <Menu.Item leftSection={<IconLogout size={16} />} onClick={onLogout}>Log out</Menu.Item>
      </Menu.Dropdown>
    </Menu>
    {changing && <ChangePassword onClose={() => setChanging(false)} />}
    </>
  )
}

function Console({ page, params }) {
  const [signedOut, setSignedOut] = useState(false)
  const [session, setSession] = useState(0)
  useEffect(() => {
    const out = () => setSignedOut(true)
    addEventListener('signed-out', out)
    return () => removeEventListener('signed-out', out)
  }, [])
  if (signedOut) return <Login onDone={() => { setSignedOut(false); setSession((n) => n + 1) }} />
  return <Shell key={session} page={page} params={params} onLogout={() => call('/console/logout', {}).then(() => setSignedOut(true)).catch(fail)} />
}

function Shell({ page, params, onLogout }) {
  const [menu, { toggle, close }] = useDisclosure()
  const [selected, setSelected] = useState(null)
  const overview = useApi('/console/overview', 5000)
  const info = overview.data
  const props = { info, reload: overview.reload, onOpen: setSelected, params }
  const ai = { status: info?.ai?.status || 'active', paused: info?.paused_brands || [] }
  return (
    <AiStatus.Provider value={ai}>
    <AppShell navbar={{ width: 232, breakpoint: 'sm', collapsed: { mobile: !menu } }} header={{ height: 56 }} padding="lg">
      <AppShell.Header>
        <Group h="100%" px="md" justify="space-between">
          <Group gap="sm">
            <Burger opened={menu} onClick={toggle} hiddenFrom="sm" size="sm" aria-label="Menu" />
            <a href="#/" className="brand" aria-label="Dellivery NDR Rescue">
              <span className="brand-mark"><IconTruckDelivery size={19} /></span>
              <span><span className="brand-name">Dellivery</span><span className="brand-product">NDR Rescue</span></span>
            </a>
          </Group>
          <Group gap="sm" wrap="nowrap">
            {info?.ai && (
              <Tooltip label={info.ai.detail || (info.ai.model ? `Rules with ${info.ai.model}` : 'Rules only')} multiline maw={300}>
                <Badge component="a" href="#/controls" size="lg" radius="sm" variant="light" color={AI[info.ai.status][0]} style={{ cursor: 'pointer' }}>{AI[info.ai.status][1]}</Badge>
              </Tooltip>
            )}
            {info?.attention_total > 0 && (
              <Badge component="a" href="#/attention" size="lg" radius="sm" color="orange" style={{ cursor: 'pointer' }} leftSection={<IconAlertTriangle size={14} />}>
                <span className="wide">Attention required </span>({info.attention_total})
              </Badge>
            )}
            <Badge variant="dot" color={overview.error ? 'red' : 'teal'} visibleFrom="xs">{overview.error ? 'Offline' : 'Live'}</Badge>
            {overview.at && <Text size="xs" c="dimmed" visibleFrom="md">Updated {overview.at.toLocaleTimeString('en-IN')}</Text>}
            <Profile onLogout={onLogout} />
          </Group>
        </Group>
      </AppShell.Header>
      <AppShell.Navbar p="sm" className="sidebar">
        {PAGES.map(([path, label, Icon]) => (
          <NavLink key={path} href={'#/' + path} label={label} leftSection={<Icon size={19} />} active={page === path}
            variant="filled" onClick={close} className="navlink" />
        ))}
      </AppShell.Navbar>
      <AppShell.Main>
        <Problem error={overview.error} />
        {page === 'cases' ? <Cases key={params.get('metric')} brands={info?.brands || []} onOpen={setSelected} params={params} />
          : page === 'attention' ? <Attention onOpen={setSelected} />
          : page === 'analytics' ? <Analytics {...props} />
            : page === 'controls' ? <Controls {...props} />
              : page === 'help' ? <Help onOpen={setSelected} />
                : <Dashboard {...props} />}
        <Drawer opened={!!selected} onClose={() => setSelected(null)} position="right" size="xl" title={<Text fw={700}>Case details</Text>}>
          {selected && <CaseDetail key={selected} id={selected} onChange={overview.reload} />}
        </Drawer>
      </AppShell.Main>
    </AppShell>
    </AiStatus.Provider>
  )
}

function App() {
  const [hash, setHash] = useState(location.hash)
  useEffect(() => {
    const update = () => setHash(location.hash)
    addEventListener('hashchange', update)
    return () => removeEventListener('hashchange', update)
  }, [])
  const chat = hash.match(/^#\/chat\/([\w-]+)$/)
  const [page, query] = hash.replace(/^#\/?/, '').split('?')
  return chat ? <Chat token={chat[1]} /> : <Console page={page} params={new URLSearchParams(query)} />
}

createRoot(document.getElementById('root')).render(
  <StrictMode>
    <MantineProvider theme={theme}><Notifications position="top-right" /><App /></MantineProvider>
  </StrictMode>,
)
