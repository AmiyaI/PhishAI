import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw/http'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { KnownProblemCode } from '../../api/types.ts'
import { createFakeAuth } from '../../test/fakeAuth.ts'
import { API_URL } from '../../test/fixtures.ts'
import { openRound, regularLearner } from '../../test/progression.ts'
import { renderApp } from '../../test/render.tsx'
import { problem, server } from '../../test/server.ts'
import { INVITATION_TOKEN, REPORT } from '../../test/team.ts'
import { FakeTeam } from '../../test/teamApi.ts'
import { DISCLOSURE } from './disclosure.ts'
import { teamFeature } from './feature.ts'
import { forgetInvitation, pendingInvitation } from './invitationLink.ts'

/** Loads a lazily loaded chunk before the first test, as render.tsx does for the site's own pages. */
await Promise.all([import('./TeamLayout.tsx'), import('./TeamHomePage.tsx'), import('./PeoplePage.tsx'), import('./TrainingPage.tsx'), import('./InvitationsPage.tsx'), import('./ActivityPage.tsx'), import('./SettingsPage.tsx'), import('./ReportPage.tsx'), import('./RecordPage.tsx'), import('./JoinPage.tsx'), import('./DueCard.tsx')])

function serve(team: FakeTeam): FakeTeam {
  server.use(
    http.all(new RegExp(`^${API_URL.replaceAll('.', '\\.')}/v1/team(?:/[^?]*)?(?:\\?.*)?$`), async ({ request }) => {
      const url = new URL(request.url)
      const text = await request.text()
      const answer = team.answer(request.method, url.pathname, text ? (JSON.parse(text) as Record<string, unknown>) : {}, url.searchParams)
      if (answer.status < 400) return HttpResponse.json(answer.body as Record<string, unknown>, { status: answer.status })
      return problem(answer.status, (answer.body as { code: KnownProblemCode }).code)
    }),
  )
  return team
}

function open(path: string, setup: ConstructorParameters<typeof FakeTeam>[0] = {}) {
  const team = serve(new FakeTeam(setup))
  const view = renderApp(path, { auth: createFakeAuth({ signedIn: true }), team: teamFeature })
  return { team, user: userEvent.setup(), ...view }
}

/** The learner answered a whole round and has not opened its results. */
function finishRound() {
  server.use(http.get(`${API_URL}/v1/me/progression`, () => HttpResponse.json({ ...regularLearner, openRound: { ...openRound, answered: 8 } })))
}

const heading = (name: string | RegExp) => screen.findByRole('heading', { level: 1, name })
const region = (name: string) => screen.getByRole('region', { name })

function remember(token = INVITATION_TOKEN) {
  window.sessionStorage.setItem('phishai-team-invitation', token)
}

beforeEach(() => {
  forgetInvitation()
  vi.useFakeTimers({ toFake: ['Date'], now: new Date('2026-12-27T15:00:00Z') })
})
afterEach(() => {
  vi.useRealTimers()
})

describe('where the environment has no teams', () => {
  it('the site has no team link, page, request or privacy text', async () => {
    const team = serve(new FakeTeam())
    const signedIn = renderApp('/app', { auth: createFakeAuth({ signedIn: true }) })
    await screen.findByRole('heading', { level: 1, name: /Level/ })
    expect(within(screen.getAllByRole('navigation', { name: 'App' })[0] ?? document.body).queryByRole('link', { name: 'Team' })).not.toBeInTheDocument()
    expect(team.calls).toEqual([])
    signedIn.unmount()
    const page = renderApp('/app/team', { auth: createFakeAuth({ signedIn: true }) })
    expect(await heading('This link leads nowhere')).toBeInTheDocument()
    page.unmount()
    renderApp('/privacy')
    await heading('Privacy')
    expect(screen.queryByRole('heading', { name: 'Teams' })).not.toBeInTheDocument()
  })
})

describe('starting a team', () => {
  it('sends the names, the time zone and which text about sharing was shown', async () => {
    const { user, team } = open('/app/team', { me: null })
    await heading('Team')
    await user.type(screen.getByLabelText('Team name'), '  Harbor Dental ')
    await user.type(screen.getByLabelText('Your name'), 'Dana')
    await user.click(screen.getByRole('button', { name: 'Create team' }))
    await heading('Harbor Dental')
    expect(team.calls.find((call) => call.method === 'POST')?.body).toEqual({
      name: 'Harbor Dental',
      displayName: 'Dana',
      timeZone: Intl.DateTimeFormat().resolvedOptions().timeZone,
      disclosureVersion: DISCLOSURE.version,
    })
    // The page changed under the button that was pressed, so what happened is said and has the focus.
    await waitFor(() => {
      expect(screen.getByText(/^Harbor Dental is ready\./)).toHaveFocus()
    })
    // A new team is told its first two steps.
    expect(await screen.findByRole('link', { name: 'Make an invitation link' })).toHaveAttribute('href', '/app/team/invitations')
    expect(screen.getByRole('link', { name: 'Assign training' })).toHaveAttribute('href', '/app/team/training')
  })

  it('asks for both names, and puts focus on the first one missing', async () => {
    const { user, team } = open('/app/team', { me: null })
    await heading('Team')
    await user.click(screen.getByRole('button', { name: 'Create team' }))
    expect(screen.getByLabelText('Team name')).toHaveFocus()
    expect(screen.getByText('Enter a name for the team.')).toBeInTheDocument()
    expect(screen.getByText('Enter your name.')).toBeInTheDocument()
    expect(team.calls.every((call) => call.method === 'GET')).toBe(true)
  })

  it('says it does not know, never that nothing happened, when the answer is lost', async () => {
    const { user } = open('/app/team', { me: null })
    await heading('Team')
    server.use(http.post(`${API_URL}/v1/team`, () => HttpResponse.error()))
    await user.type(screen.getByLabelText('Team name'), 'A')
    await user.type(screen.getByLabelText('Your name'), 'B')
    await user.click(screen.getByRole('button', { name: 'Create team' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('We could not tell if your team was created.')
  })
})

describe('an invitation', () => {
  it('shows who runs the team and everything managers will and will not see, before the button that joins', async () => {
    remember()
    open('/app/join', { me: null })
    await heading('Join Harbor Dental')
    expect(screen.getByText(/Dana Whitfield runs this team/)).toBeInTheDocument()
    const button = screen.getByRole('button', { name: 'Join the team' })
    for (const line of [...DISCLOSURE.sees.map((entry) => entry.text), ...DISCLOSURE.neverSees, ...DISCLOSURE.leaving, ...DISCLOSURE.limits]) {
      const said = screen.getByText(line)
      expect(said.compareDocumentPosition(button) & Node.DOCUMENT_POSITION_FOLLOWING, line).toBeTruthy()
    }
  })

  it('joins with the name typed there, forgets the link and opens the team', async () => {
    remember()
    const { user, team } = open('/app/join', { me: null })
    await heading('Join Harbor Dental')
    // The email address is never offered as the name: the person chooses what the team sees.
    expect(screen.getByLabelText('Your name')).toHaveValue('')
    await user.type(screen.getByLabelText('Your name'), 'Noor')
    await user.click(screen.getByRole('button', { name: 'Join the team' }))
    await heading('Harbor Dental')
    expect(screen.getByText('You are in Harbor Dental.')).toHaveFocus()
    expect(team.calls.find((call) => call.path === '/v1/team/join')?.body).toEqual({ token: INVITATION_TOKEN, displayName: 'Noor', disclosureVersion: DISCLOSURE.version })
    expect(pendingInvitation()).toBeNull()
  })

  it('is asked for once more when it does not work, and is forgotten', async () => {
    remember()
    serve(new FakeTeam({ me: null })).linkWorks = false
    const team = new FakeTeam({ me: null })
    team.linkWorks = false
    serve(team)
    renderApp('/app/join', { auth: createFakeAuth({ signedIn: true }), team: teamFeature })
    await heading('This link does not work')
    await waitFor(() => {
      expect(pendingInvitation()).toBeNull()
    })
  })

  it('says that the owner has the name typed, and still lets the person join with it', async () => {
    remember()
    const { user, team } = open('/app/join', { me: null })
    await heading('Join Harbor Dental')
    await user.type(screen.getByLabelText('Your name'), 'dana whitfield')
    expect(screen.getByText(/^Dana Whitfield runs this team\. If you share the name/)).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Join the team' }))
    await heading('Harbor Dental')
    expect(team.calls.filter((call) => call.path === '/v1/team/join')).toHaveLength(1)
  })

  it('says a full team is full, and keeps the link', async () => {
    remember()
    const { user } = open('/app/join', { me: null, seatLimit: 5 })
    await heading('Join Harbor Dental')
    await user.type(screen.getByLabelText('Your name'), 'Noor')
    await user.click(screen.getByRole('button', { name: 'Join the team' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('The team has no free seat.')
    expect(pendingInvitation()).toBe(INVITATION_TOKEN)
  })

  it('can be turned down, which joins nothing and forgets it', async () => {
    remember()
    const { user, team, router } = open('/app/join', { me: null })
    await heading('Join Harbor Dental')
    await user.click(screen.getByRole('button', { name: 'Not now' }))
    await waitFor(() => {
      expect(router.state.location.pathname).toBe('/app')
    })
    expect(pendingInvitation()).toBeNull()
    expect(team.calls.some((call) => call.path === '/v1/team/join')).toBe(false)
  })

  it('without one, says where to get it', async () => {
    open('/app/join', { me: null })
    await heading('No invitation here')
  })

  it('waits on Home for someone who made an account first', async () => {
    remember()
    open('/app', { me: null })
    expect(await screen.findByRole('link', { name: 'See the invitation' })).toHaveAttribute('href', '/app/join')
  })

  it('is why a signed out visitor is asked to sign in', async () => {
    remember()
    serve(new FakeTeam({ me: null }))
    renderApp('/app/join', { auth: createFakeAuth(), team: teamFeature })
    await heading('Sign in')
    expect(screen.getByText(/You are invited to a team/)).toBeInTheDocument()
  })
})

describe('a member', () => {
  it('sees what is due and exactly what the managers see, and none of the managers’ pages', async () => {
    const { team } = open('/app/team', { me: 'member-grace' })
    await heading('Harbor Dental')
    const training = region('Your training')
    expect(within(training).getByText('3 rounds every month')).toBeInTheDocument()
    expect(within(training).getByText(/Due Jan 15, 2027/)).toBeInTheDocument()
    expect(within(training).getByRole('link', { name: 'Start a round' })).toHaveAttribute('href', '/app/round')
    const seen = region('What your managers see')
    expect(seen).toHaveTextContent('Dana Whitfield (owner), Omar Haddad (manager)')
    expect(within(seen).getByText('Rounds finished').nextSibling).toHaveTextContent('4')
    expect(screen.queryByRole('navigation', { name: 'Team' })).not.toBeInTheDocument()
    expect(team.calls.map((call) => call.path)).toEqual(['/v1/team'])
  })

  it.each(['people', 'training', 'invitations', 'activity', 'settings', 'report', 'report/member-luis'])('is sent back from %s without a request for it', async (page) => {
    const { team, router } = open(`/app/team/${page}`, { me: 'member-grace' })
    await heading('Harbor Dental')
    expect(router.state.location.pathname).toBe('/app/team')
    expect(team.calls.map((call) => call.path)).toEqual(['/v1/team'])
  })

  it('changes their own name', async () => {
    const { user } = open('/app/team', { me: 'member-grace' })
    await heading('Harbor Dental')
    const field = screen.getByLabelText('Your name in this team')
    await user.clear(field)
    await user.type(field, 'Grace L.')
    await user.click(screen.getByRole('button', { name: 'Save name' }))
    expect(await screen.findByText('Your name is saved.')).toBeInTheDocument()
    expect(screen.getByDisplayValue('Grace L.')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Save name' })).toHaveFocus()
    expect(await within(region('What your managers see')).findByText('Grace L.')).toBeInTheDocument()
  })

  it('is told when the name they type is a manager’s, before saving it', async () => {
    const { user } = open('/app/team', { me: 'member-grace' })
    await heading('Harbor Dental')
    const field = screen.getByLabelText('Your name in this team')
    expect(screen.queryByText(/is in this team already/)).not.toBeInTheDocument()
    await user.clear(field)
    await user.type(field, 'omar haddad')
    expect(screen.getByText(/^Omar Haddad is in this team already\./)).toBeInTheDocument()
  })

  it('is told that a round they finished shows once they have opened its results, with the way there', async () => {
    finishRound()
    open('/app/team', { me: 'member-grace' })
    await heading('Harbor Dental')
    const training = region('Your training')
    expect(await within(training).findByText(/^You finished a round and have not opened its results yet\./)).toBeInTheDocument()
    expect(within(training).getByRole('link', { name: 'See your results' })).toHaveAttribute('href', '/app/round')
    expect(within(training).queryByRole('link', { name: 'Start a round' })).not.toBeInTheDocument()
  })

  it('who was removed meanwhile is told so, not shown a form as if they had never been in a team', async () => {
    const { user, team } = open('/app/team', { me: 'member-grace' })
    await heading('Harbor Dental')
    team.me = null
    const field = screen.getByLabelText('Your name in this team')
    await user.type(field, ' L.')
    await user.click(screen.getByRole('button', { name: 'Save name' }))
    await heading('Team')
    await waitFor(() => {
      expect(screen.getByText('You are no longer in Harbor Dental. Anything you were still changing was not saved.')).toHaveFocus()
    })
  })

  it('is told when they have changed their name too often today', async () => {
    const { user, team } = open('/app/team', { me: 'member-grace' })
    await heading('Harbor Dental')
    team.next.set('/v1/team/display-name', { status: 409, body: { code: 'conflict' } })
    const name = screen.getByLabelText('Your name in this team')
    await user.clear(name)
    await user.type(name, 'Grace K.')
    await user.click(screen.getByRole('button', { name: 'Save name' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('You have changed your name as often as you can today. Try again tomorrow.')
  })

  it('leaves after being told what it does', async () => {
    const { user, team } = open('/app/team', { me: 'member-grace' })
    await heading('Harbor Dental')
    await user.click(screen.getByRole('button', { name: 'Leave this team' }))
    expect(screen.getByText('Leave Harbor Dental?')).toHaveFocus()
    expect(team.calls.some((call) => call.path === '/v1/team/leave')).toBe(false)
    await user.click(screen.getByRole('button', { name: 'Leave the team' }))
    await heading('Team')
    expect(await screen.findByText('You left Harbor Dental.')).toHaveFocus()
  })

  it('gets focus back on the button when they stay', async () => {
    const { user } = open('/app/team', { me: 'member-grace' })
    await heading('Harbor Dental')
    await user.click(screen.getByRole('button', { name: 'Leave this team' }))
    await user.click(screen.getByRole('button', { name: 'Stay' }))
    expect(screen.getByRole('button', { name: 'Leave this team' })).toHaveFocus()
  })

  it('has a dated record of their own, with no score in it', async () => {
    open('/app/team/record', { me: 'member-grace' })
    await heading('Grace Lindqvist')
    const main = screen.getByRole('main')
    expect(main).toHaveTextContent('Record of phishing awareness practice in Harbor Dental, as of December 27, 2026.')
    expect(main).toHaveTextContent('Done on Dec 12, 2026')
    expect(main).not.toHaveTextContent(/%|accuracy|score|passed|certif|complian|click rate|law\b/i)
  })
})

describe('Home', () => {
  it('says what is due next', async () => {
    open('/app', { me: 'member-grace' })
    const card = await screen.findByRole('region', { name: 'Harbor Dental asks for 2 more rounds' })
    expect(card).toHaveTextContent('3 rounds every month, 1 done. Due by Jan 15, 2027.')
    expect(within(card).getByRole('link', { name: 'See your training' })).toHaveAttribute('href', '/app/team')
  })

  it('says why a round that is finished is not counted yet', async () => {
    finishRound()
    open('/app', { me: 'member-grace' })
    const card = await screen.findByRole('region', { name: 'Harbor Dental asks for 2 more rounds' })
    expect(await within(card).findByText(/Your team sees it once you do, on the day you finished it\./)).toBeInTheDocument()
  })

  it('says nothing to someone with nothing due', async () => {
    const { team } = open('/app', { me: 'member-omar' })
    await screen.findByRole('heading', { level: 1, name: /Level/ })
    await waitFor(() => {
      expect(team.calls).toHaveLength(1)
    })
    expect(screen.queryByText(/asks for/)).not.toBeInTheDocument()
  })
})

describe('a manager', () => {
  it('opens on how the team is doing', async () => {
    open('/app/team', { me: 'member-omar' })
    await heading('Harbor Dental')
    const now = await screen.findByRole('region', { name: 'The team now' })
    expect(now).toHaveTextContent('5 people in the team, 4 with at least one round finished.')
    expect(now).toHaveTextContent('2 of 5 done')
    // Who is behind, and how long they have.
    expect(now).toHaveTextContent('Still to do it, 19 days left')
    expect(now).toHaveTextContent('Grace Lindqvist, Luis Ferreira, Priya Raman')
    expect(within(now).getByRole('link', { name: 'Invite people' })).toHaveAttribute('href', '/app/team/invitations')
    // Settings are the owner's.
    expect(within(screen.getByRole('navigation', { name: 'Team' })).getAllByRole('link').map((link) => link.textContent)).toEqual(['Overview', 'People', 'Training', 'Invitations', 'Report', 'Activity'])
  })

  it('manages members only: not the owner, another manager or themselves', async () => {
    const { user } = open('/app/team/people', { me: 'member-omar' })
    await heading('People')
    expect(screen.getAllByRole('button', { name: /^Manage/ }).map((button) => button.getAttribute('aria-label'))).toEqual(['Manage Grace Lindqvist', 'Manage Luis Ferreira', 'Manage Priya Raman'])
    await user.click(screen.getByRole('button', { name: 'Manage Luis Ferreira' }))
    expect(screen.queryByRole('button', { name: 'Make a manager' })).not.toBeInTheDocument()
  })

  it('removes a person after a question, and focus stays in the list', async () => {
    const { user } = open('/app/team/people')
    await heading('People')
    await user.click(screen.getByRole('button', { name: 'Manage Luis Ferreira' }))
    await user.click(screen.getByRole('button', { name: 'Remove from the team: Luis Ferreira' }))
    expect(screen.getByText('Remove Luis Ferreira?')).toHaveFocus()
    await user.click(screen.getByRole('button', { name: 'Remove them' }))
    await waitFor(() => {
      expect(screen.queryByText('Luis Ferreira')).not.toBeInTheDocument()
    })
    expect(screen.getByText('4 people')).toHaveFocus()
  })

  it('follows a role that changed meanwhile, without saying what is behind it', async () => {
    const { user, team } = open('/app/team/people', { me: 'member-omar' })
    await heading('People')
    await user.click(screen.getByRole('button', { name: 'Manage Luis Ferreira' }))
    await user.click(screen.getByRole('button', { name: 'Remove from the team: Luis Ferreira' }))
    team.setRole('member-omar', 'member')
    await user.click(screen.getByRole('button', { name: 'Remove them' }))
    // The team is read again: a member now, so back on the member's page.
    await heading('Harbor Dental')
    expect(screen.getByText(/You are in this team/)).toBeInTheDocument()
    await waitFor(() => {
      expect(screen.getByText('You are not a manager of Harbor Dental any more. Anything you were still changing was not saved.')).toHaveFocus()
    })
    expect(team.report.members.some((member) => member.id === 'member-luis')).toBe(true)
  })

  it('is told once: the notice is gone from the next page', async () => {
    const { user, team } = open('/app/team/people', { me: 'member-omar' })
    await heading('People')
    team.setRole('member-omar', 'member')
    await user.click(screen.getByRole('button', { name: 'Manage Luis Ferreira' }))
    await user.click(screen.getByRole('button', { name: 'Remove from the team: Luis Ferreira' }))
    await user.click(screen.getByRole('button', { name: 'Remove them' }))
    await screen.findByText(/^You are not a manager/)
    await user.click(screen.getByRole('link', { name: 'See your record' }))
    await heading('Omar Haddad')
    await user.click(screen.getByRole('link', { name: 'Back to the team' }))
    await heading('Harbor Dental')
    expect(screen.queryByText(/^You are not a manager/)).not.toBeInTheDocument()
  })

  it('reads the list with the training said once, and each person’s outcome beside their name', async () => {
    open('/app/team/people')
    await heading('People')
    const main = screen.getByRole('main')
    expect(within(main).getAllByText(/3 rounds every month/)).toHaveLength(1)
    expect(main).toHaveTextContent('2 of 5 done')
    // After the team's own row of pages.
    const people = within(main).getAllByRole('listitem').slice(-5)
    expect(people.map((item) => item.textContent)).toEqual([
      'Dana Whitfield (you), ownerDone on Dec\u00a022,\u00a02026',
      'Omar Haddad, managerDone on Dec\u00a026,\u00a02026Manage',
      'Grace Lindqvist, memberTo doManage',
      'Luis Ferreira, memberTo doManage',
      'Priya Raman, memberTo doManage',
    ])
    expect(within(main).getByRole('link', { name: 'Grace Lindqvist' })).toHaveAttribute('href', '/app/team/report/member-grace')
  })

  it('tells two people with one name apart, in the list and before removing one', async () => {
    const [dana, omar, grace, luis, ...others] = REPORT.members
    if (!dana || !omar || !grace || !luis) throw new Error('The test team is too small')
    const { user } = open('/app/team/people', { report: { ...REPORT, members: [dana, omar, grace, { ...luis, name: 'Dana Whitfield' }, ...others] } })
    await heading('People')
    const name = 'Dana Whitfield (joined Nov\u00a020,\u00a02026)'
    await user.click(screen.getByRole('button', { name: `Manage ${name}` }))
    await user.click(screen.getByRole('button', { name: `Remove from the team: ${name}` }))
    expect(screen.getByRole('group', { name: `Remove ${name}?` })).toBeInTheDocument()
  })

  it('assigns training that repeats, and says in words what it asks', async () => {
    const { user, team } = open('/app/team/training')
    await heading('Training')
    const count = screen.getByLabelText('Rounds each')
    await user.clear(count)
    await user.type(count, '2')
    await user.click(screen.getByRole('radio', { name: 'Quarterly' }))
    expect(screen.getByText(/Everyone in the team finishes 2 rounds by Jan 26, 2027\. Then the same again every 3 months/)).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Assign training' }))
    expect(await screen.findByText(/^Assigned\./)).toBeInTheDocument()
    expect(team.calls.find((call) => call.path === '/v1/team/assignments')?.body).toEqual({ rounds: 2, dueOn: '2027-01-26', repeat: 'quarterly' })
    expect(within(region('Running now')).getByRole('heading', { name: '2 rounds every 3 months' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Assign training' })).toHaveFocus()
  })

  it('asks before the same training is assigned a second time', async () => {
    const { user, team } = open('/app/team/training')
    await heading('Training')
    const assigned = () => team.calls.filter((call) => call.path === '/v1/team/assignments').length
    await user.click(screen.getByRole('button', { name: 'Assign training' }))
    await screen.findByText(/^Assigned\./)
    await user.click(screen.getByRole('button', { name: 'Assign training' }))
    expect(await screen.findByText(/^The same training is running already: 3 rounds, due Jan/)).toBeInTheDocument()
    expect(screen.queryByText(/^Assigned\./)).not.toBeInTheDocument()
    expect(assigned()).toBe(1)
    await user.click(screen.getByRole('button', { name: 'Assign it again' }))
    await screen.findByText(/^Assigned\./)
    expect(assigned()).toBe(2)
  })

  it('at the limit is told to do something the page has a button for', async () => {
    const { user, team } = open('/app/team/training')
    await heading('Training')
    team.next.set('/v1/team/assignments', { status: 409, body: { code: 'conflict' } })
    await user.click(screen.getByRole('button', { name: 'Assign training' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('End one that is still running, or wait until one is over.')
    expect(within(region('Running now')).getByRole('button', { name: /^End this training/ })).toBeInTheDocument()
    expect(within(region('Over')).queryByRole('button', { name: /^End this training/ })).not.toBeInTheDocument()
  })

  it('refuses a number or a day the API would, before asking it', async () => {
    const { user, team } = open('/app/team/training')
    await heading('Training')
    const count = screen.getByLabelText('Rounds each')
    await user.clear(count)
    await user.type(count, '21')
    await user.click(screen.getByRole('button', { name: 'Assign training' }))
    expect(count).toHaveFocus()
    expect(screen.getByText('Enter a number from 1 to 20.')).toBeInTheDocument()
    expect(team.calls.some((call) => call.path === '/v1/team/assignments')).toBe(false)
  })

  it('ends training, which keeps what is past', async () => {
    const { user } = open('/app/team/training')
    await heading('Training')
    await user.click(screen.getByRole('button', { name: /^End this training/ }))
    await user.click(screen.getByRole('button', { name: 'End it' }))
    expect(await screen.findByText('No training is running')).toBeInTheDocument()
    expect(within(region('Over')).getByRole('heading', { name: '3 rounds every month' })).toBeInTheDocument()
  })

  it('makes a link that is shown once, with its secret after the #', async () => {
    const { user, team } = open('/app/team/invitations')
    await heading('Invitations')
    expect(screen.getByText('5 of 25 in use')).toBeInTheDocument()
    await user.type(screen.getByLabelText('Note for yourself (optional)'), 'New hires')
    const uses = screen.getByLabelText('How many people can use it')
    await user.clear(uses)
    await user.type(uses, '4')
    await user.click(screen.getByRole('radio', { name: '14 days' }))
    await user.click(screen.getByRole('button', { name: 'Make a link' }))
    expect(await screen.findByRole('heading', { name: 'Your link is ready. Copy it now' })).toHaveFocus()
    expect(screen.getByLabelText('Invitation link')).toHaveValue(`${window.location.origin}/app/join#${INVITATION_TOKEN}`)
    expect(team.calls.find((call) => call.method === 'POST')?.body).toEqual({ label: 'New hires', expiresInDays: 14, maxUses: 4 })
    await user.click(screen.getByRole('button', { name: 'Copy link' }))
    expect(await screen.findByRole('button', { name: 'Copied' })).toBeInTheDocument()
    expect(await navigator.clipboard.readText()).toBe(`${window.location.origin}/app/join#${INVITATION_TOKEN}`)
  })

  it('says how many can join when a link lets in more people than there are seats', async () => {
    const { user } = open('/app/team/invitations', { seatLimit: 11 })
    await heading('Invitations')
    const uses = screen.getByLabelText('How many people can use it')
    expect(uses).toHaveAccessibleDescription('The team has 6 seats left.')
    await user.clear(uses)
    await user.type(uses, '100')
    expect(uses).toHaveAccessibleDescription('The team has 6 seats left, so only 6 can join now.')
    await user.click(screen.getByRole('button', { name: 'Make a link' }))
    await screen.findByRole('heading', { name: 'Your link is ready. Copy it now' })
    expect(screen.getByText(/^It is shown once\. Up to 100 people/)).toHaveTextContent('The team has 6 seats left, so only 6 can join now.')
  })

  it('selects the link when the browser does not let the page copy it', async () => {
    const { user } = open('/app/team/invitations')
    await heading('Invitations')
    await user.click(screen.getByRole('button', { name: 'Make a link' }))
    await screen.findByRole('heading', { name: 'Your link is ready. Copy it now' })
    vi.spyOn(navigator.clipboard, 'writeText').mockRejectedValue(new Error('refused'))
    await user.click(screen.getByRole('button', { name: 'Copy link' }))
    expect(await screen.findByText(/did not allow copying/)).toBeInTheDocument()
    expect(screen.getByLabelText('Invitation link')).toHaveFocus()
  })

  it('counts how often a link was used, not people, since someone can join with it twice', async () => {
    const { team } = open('/app/team/invitations', { me: 'member-dana' })
    const used = team.invitations[0]
    if (!used) throw new Error('The stand in has no link')
    team.invitations = [{ ...used, uses: 2, maxUses: 5 }]
    expect(await screen.findByText(/^Used 2 of 5 times\./)).toBeInTheDocument()
    expect(screen.getByText('Someone who leaves and joins again uses a link twice.')).toBeInTheDocument()
  })

  it('withdraws a link', async () => {
    const { user } = open('/app/team/invitations')
    await heading('Invitations')
    await user.click(screen.getByRole('button', { name: 'Withdraw the link: Front desk' }))
    await user.click(screen.getByRole('button', { name: 'Withdraw it' }))
    expect(await screen.findByText('No link is open')).toBeInTheDocument()
    expect(screen.getByText('No links')).toHaveFocus()
  })

  it('cannot make a link for a team without a free seat', async () => {
    open('/app/team/invitations', { seatLimit: 5 })
    await heading('Invitations')
    expect(screen.getByText('Every seat is taken')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Make a link' })).not.toBeInTheDocument()
  })

  it('reads the activity log back to the start', async () => {
    const { user } = open('/app/team/activity')
    await heading('Activity')
    expect(screen.getByText('Priya Raman joined')).toBeInTheDocument()
    expect(screen.getByText('Omar Haddad removed someone from the team')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Show older entries' }))
    expect(await screen.findByText('Dana Whitfield created the team')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Show older entries' })).not.toBeInTheDocument()
  })
})

describe('the report', () => {
  it('says what was done and when, person by person, and nothing it cannot stand behind', async () => {
    open('/app/team/report')
    await heading('Phishing awareness training: Harbor Dental')
    const main = screen.getByRole('main')
    expect(main).toHaveTextContent('Practice done on PhishAI from November 2, 2026 to December 27, 2026.')
    const rows = within(screen.getByRole('table')).getAllByRole('row')
    expect(rows).toHaveLength(6)
    expect(rows[4]).toHaveTextContent('Luis FerreiraMemberNov 20, 20261Dec 2, 2026')
    expect(main).toHaveTextContent('Fewer than 5 people practised')
    expect(main).not.toHaveTextContent(/click rate|complian|certif|regulat|insur|\blaws?\b|reduce|safer|protect/i)
  })

  it('leaves out of a training the people who joined after it was due', async () => {
    open('/app/team/report')
    await heading('Phishing awareness training: Harbor Dental')
    const once = screen.getByRole('heading', { name: /^1 round, due Nov/ }).closest('li') ?? document.body
    expect(once).toHaveTextContent('3 of 3 done')
    expect(once).not.toHaveTextContent('Priya Raman')
  })

  it('is handed over as a file made in the page', async () => {
    const { user } = open('/app/team/report')
    await heading('Phishing awareness training: Harbor Dental')
    const made: Blob[] = []
    const createObjectURL = vi.spyOn(URL, 'createObjectURL').mockImplementation((blob) => {
      made.push(blob as Blob)
      return 'blob:report'
    })
    vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => undefined)
    const clicked = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => undefined)
    await user.click(screen.getByRole('button', { name: 'Download as CSV' }))
    expect(createObjectURL).toHaveBeenCalledOnce()
    expect(clicked).toHaveBeenCalledOnce()
    expect(await made[0]?.text()).toContain('"Grace Lindqvist"')
  })

  it('has a record for each person, and says no more than that about one who is not there', async () => {
    const { router } = open('/app/team/report/member-luis')
    await heading('Luis Ferreira')
    expect(screen.getByRole('main')).toHaveTextContent('Not done')
    // A record is part of the report, so the team's row still says where the reader is.
    expect(within(screen.getByRole('navigation', { name: 'Team' })).getByRole('link', { current: 'page' })).toHaveTextContent('Report')
    await router.navigate('/app/team/report/member-of-another-team')
    await heading('Record')
    expect(screen.getByRole('main')).toHaveTextContent('That is not there any more, or your role in the team has changed.')
  })
})

describe('the owner', () => {
  it('renames the team, is told so, and keeps the keyboard where it was', async () => {
    const { user } = open('/app/team/settings')
    await heading('Settings')
    const field = screen.getByLabelText('Team name')
    await user.clear(field)
    await user.type(field, 'Harbor Dental Group{Enter}')
    expect(await screen.findByText('The team’s name is saved.')).toBeInTheDocument()
    expect(field).toHaveFocus()
    expect(field).toHaveValue('Harbor Dental Group')
    // Typing again is a new change, which is not saved yet.
    await user.type(field, 's')
    expect(screen.queryByText('The team’s name is saved.')).not.toBeInTheDocument()
  })

  it('hands the team to a manager and becomes one', async () => {
    const { user, team } = open('/app/team/settings')
    await heading('Settings')
    await user.click(await screen.findByRole('button', { name: 'Hand over the team to Omar Haddad' }))
    await user.click(screen.getByRole('button', { name: 'Hand it over' }))
    await heading('Harbor Dental')
    expect(screen.getByText(/You are a manager of it/)).toHaveFocus()
    expect(team.calls.find((call) => call.path === '/v1/team/transfer')?.body).toEqual({ memberId: 'member-omar' })
  })

  it('deletes the team only after typing its name', async () => {
    const { user, team } = open('/app/team/settings')
    await heading('Settings')
    await user.click(screen.getByRole('button', { name: 'Delete this team' }))
    const button = screen.getByRole('button', { name: 'Delete it for good' })
    expect(button).toHaveAttribute('aria-disabled', 'true')
    await user.click(button)
    expect(team.calls.some((call) => call.path === '/v1/team/deletion')).toBe(false)
    await user.type(screen.getByLabelText('Type Harbor Dental to confirm'), 'Harbor Dental')
    await user.click(button)
    await screen.findByLabelText('Team name')
    await waitFor(() => {
      expect(screen.getByText('Harbor Dental is deleted.')).toHaveFocus()
    })
    expect(team.me).toBeNull()
  })

  it('makes a member a manager', async () => {
    const { user, team } = open('/app/team/people')
    await heading('People')
    await user.click(screen.getByRole('button', { name: 'Manage Grace Lindqvist' }))
    await user.click(screen.getByRole('button', { name: 'Make a manager' }))
    expect(await screen.findByRole('button', { name: 'Make a member' })).toHaveFocus()
    expect(screen.getByText('Grace Lindqvist is a manager now.')).toHaveAttribute('role', 'status')
    expect(team.calls.find((call) => call.path === '/v1/team/members/member-grace/role')?.body).toEqual({ role: 'manager' })
  })
})

describe('when a page does not load', () => {
  it.each([
    ['/app/team', '/v1/team', 'Your team did not load. Try again in a moment.'],
    ['/app/team/people', '/v1/team/report', 'The people in your team did not load. Try again in a moment.'],
    ['/app/team/invitations', '/v1/team/invitations', 'The invitation links did not load. Try again in a moment.'],
    ['/app/team/activity', '/v1/team/activity', 'The activity log did not load. Try again in a moment.'],
    ['/app/team/report', '/v1/team/report', 'The report did not load. Try again in a moment.'],
  ])('%s says so and reads again on request', async (page, path, message) => {
    const team = new FakeTeam()
    team.next.set(path, { status: 500, body: { code: 'internal_error' } })
    serve(team)
    renderApp(page, { auth: createFakeAuth({ signedIn: true }), team: teamFeature })
    expect(await screen.findByRole('alert')).toHaveTextContent(message)
    await userEvent.setup().click(screen.getByRole('button', { name: 'Try again' }))
    await waitFor(() => {
      expect(screen.queryByRole('alert')).not.toBeInTheDocument()
    })
  })
})

describe('the privacy page where there are teams', () => {
  it('says what the join page says', async () => {
    renderApp('/privacy', { team: teamFeature })
    await heading('Privacy')
    const section = screen.getByRole('heading', { name: 'Teams' }).closest('section') ?? document.body
    expect(section).toHaveTextContent('They never see: which messages you got right or wrong; your own accuracy;')
    expect(section).toHaveTextContent('this tab’s session storage holds it until you join')
  })
})
