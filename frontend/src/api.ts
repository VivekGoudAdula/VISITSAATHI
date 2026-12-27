export type Visit = {
  id: number
  visit_date: string
  customer: string
  appliance: string
  technician: string
  slot_start: string
  status: string
  reason: string | null
  do_not_call: boolean
  call_id: string | null
  active: boolean
}

type Scheduled = Pick<Visit, 'technician' | 'customer' | 'appliance' | 'slot_start' | 'reason'> & {
  visit_id: number
}
type Waiting = Pick<Visit, 'id' | 'customer' | 'appliance' | 'slot_start'>
type Handoff = Pick<Visit, 'customer' | 'do_not_call' | 'reason'> & {
  visit_id: number
  reply: string
  priority: 'urgent' | 'normal'
}

export type Board = {
  visits: Visit[]
  schedule: Scheduled[]
  waitlist: Waiting[]
  handoffs: Handoff[]
}

export type Turn = {
  call_id: string
  turn: number
  reply: string | null
  message: string
  route: string
  outcome: string
  context: {
    expected?: string
    details?: { problem?: string, landmark?: string, preferred_slot?: string }
    engine?: string
    faq_id?: string
    decision?: { reason: string, refill?: { reason: string } }
  }
}

export type Scenario = {
  name: string
  replies: string[]
  expected: string
  actual: string
  route: string
  message: string
  passed: boolean
}

export async function api<T>(path: string, payload?: object): Promise<T> {
  let response
  try {
    response = await fetch('/api' + path, {
      method: payload ? 'POST' : 'GET',
      headers: payload ? { 'Content-Type': 'application/json' } : {},
      body: payload ? JSON.stringify(payload) : undefined,
      signal: AbortSignal.timeout(30000),
    })
  } catch {
    throw new Error('No response from the API. Check the connection and try again.')
  }
  if (!response.ok) {
    const body = await response.json().catch(() => null)
    throw new Error(typeof body?.detail === 'string' ? body.detail : 'Could not reach the dispatch service.')
  }
  return response.json()
}

export async function fetchBoard(): Promise<Board> {
  const [visits, schedule, waitlist, handoffs] = await Promise.all([
    api<Visit[]>('/visits'), api<Scheduled[]>('/schedule'),
    api<Waiting[]>('/waitlist'), api<Handoff[]>('/handoffs'),
  ])
  return { visits, schedule, waitlist, handoffs }
}

export const historyFor = (id: string) => api<Turn[]>('/calls/' + id)
export const startCall = (visit: Visit) => api<Turn>('/visits/' + visit.id + '/calls', {})
export const replyTo = (last: Turn, reply: string) =>
  api<Turn>('/calls/' + last.call_id + '/turns', { turn: last.turn + 1, reply })
