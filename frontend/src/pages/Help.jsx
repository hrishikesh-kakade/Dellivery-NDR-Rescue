import { Anchor, List, Skeleton, Table, Text } from '@mantine/core'
import { useApi } from '../api'
import { PageHead, Panel, Problem, State, when } from '../ui'

function OptOuts({ onOpen }) {
  const list = useApi('/console/optouts', 15000)
  if (!list.data) return list.error ? <Problem error={list.error} /> : <Skeleton h={80} />
  const { phones, cases } = list.data
  if (!phones) return <Text size="sm" c="dimmed">No phone number has opted out.</Text>
  return (
    <>
      <Text size="sm" mb="xs">{phones} blocked phone number{phones > 1 ? 's' : ''}, {cases.length} affected shipment{cases.length === 1 ? '' : 's'} shown.</Text>
      <Table.ScrollContainer minWidth={520}>
        <Table>
          <Table.Thead><Table.Tr>{['AWB', 'Phone', 'Brand', 'Case state', 'Opted out'].map((h) => <Table.Th key={h}>{h}</Table.Th>)}</Table.Tr></Table.Thead>
          <Table.Tbody>{cases.map((c) => (
            <Table.Tr key={c.id}>
              <Table.Td><Anchor component="button" size="sm" onClick={() => onOpen(c.id)}>{c.awb}</Anchor></Table.Td>
              <Table.Td>{c.phone}</Table.Td>
              <Table.Td>{c.brand}</Table.Td>
              <Table.Td><State value={c.state} /></Table.Td>
              <Table.Td>{when(c.opted_out_at)}</Table.Td>
            </Table.Tr>
          ))}</Table.Tbody>
        </Table>
      </Table.ScrollContainer>
    </>
  )
}

export default function Help({ onOpen }) {
  return (
    <>
      <PageHead title="Help" note="What to do when something needs you." />
      <Panel title="When AI is off" mb="md"><List size="sm" spacing={4}>
        <List.Item>AI off means the kill switch or a brand pause in Controls. No model is called, and no automatic opening, reminder or TMS write goes out.</List.Item>
        <List.Item>Customer messages still get rule-based replies: delivery status, day and time, payment and address requests, TEAM and STOP.</List.Item>
        <List.Item>After the customer confirms, they are told it is not booked yet and the case moves to Needs ops. Open it and press Send to TMS.</List.Item>
        <List.Item>Cases you have taken over get no automatic replies. Send opening message works for New cases because it is a fixed template.</List.Item>
        <List.Item>Release to AI is disabled until AI is switched on.</List.Item>
      </List></Panel>
      <Panel title="Resolving a case" mb="md"><List size="sm" spacing={4}>
        <List.Item>Allowed for New, waiting and Needs ops cases. Not for opted-out numbers, or while a write is pending or unproven.</List.Item>
        <List.Item>First check the shipment under TMS verification. Then choose an outcome, write a note and confirm.</List.Item>
        <List.Item>The app reads the TMS again. A booking, address, prepaid or return outcome is refused if the TMS does not show it.</List.Item>
        <List.Item>Resolving writes nothing to the TMS. The Writes tab shows it as a check without a write, with your name.</List.Item>
        <List.Item>Writes you send from here are labelled Operator; automatic ones are labelled Agent.</List.Item>
      </List></Panel>
      <Panel title="Unknown TMS write" mb="md"><List size="sm">
        <List.Item>Open the case, read the shipment under TMS verification.</List.Item>
        <List.Item>Press Re-check unknown write. If still unproven, take over and contact the customer.</List.Item>
        <List.Item>The case cannot be resolved until the write is proven or has failed.</List.Item>
      </List></Panel>
      <Panel title="Wrong re-attempt" mb="md"><Text size="sm">Take over, read History, book the correct slot in the TMS, then resolve as Delivery re-attempt booked. The agent never changes a booked attempt.</Text></Panel>
      <Panel title="Customer asks for support" mb="md"><Text size="sm">Asking who to contact gets a reply explaining TEAM. When the customer sends TEAM, the case shows under Needs review: take over and reply in the conversation.</Text></Panel>
      <Panel title="TEAM, change requests and resolved cases" mb="md"><List size="sm" spacing={4}>
        <List.Item>Only the word TEAM, sent by the customer, marks a case Needs review. The AI then stays silent.</List.Item>
        <List.Item>Other requests for help get a reply that tells the customer about TEAM. The label does not change.</List.Item>
        <List.Item>A change asked for after booking, or going back to cash after switching to prepaid, is listed under Attention. Nothing is reversed automatically.</List.Item>
        <List.Item>A resolved case can be reopened or closed from its details, with a note.</List.Item>
      </List></Panel>
      <Panel title="STOP (opt-out)" mb="md"><List size="sm" spacing={4}>
        <List.Item>When a customer sends STOP or asks not to be messaged, they get one acknowledgement and the TMS opt-out is requested.</List.Item>
        <List.Item>The block is on the phone number, so it covers every shipment for that number.</List.Item>
        <List.Item>Openings, reminders, AI replies and operator messages to that number are all blocked.</List.Item>
        <List.Item>You can see blocked shipments below. There is no way to lift a block in this console, on purpose.</List.Item>
        <List.Item>If a customer asks support to receive messages again: do not message them from here. Record the request and escalate it to whoever owns consent at Dellivery.</List.Item>
      </List></Panel>
      <Panel title="Blocked by opt-out"><OptOuts onOpen={onOpen} /></Panel>
    </>
  )
}
