import type { MyTraining, TeamReport, TeamTrainingPeriod } from '../../api/types.ts'

/** The caller's own training that is still to do, the nearest due first. */
export function openTraining(training: readonly MyTraining[]): MyTraining[] {
  return training.filter((period) => period.status === 'to_do').sort((a, b) => a.dueOn.localeCompare(b.dueOn))
}

/** The periods of each assignment together, in the order the report lists them (the latest due first). */
export function byAssignment(training: readonly TeamTrainingPeriod[]): TeamTrainingPeriod[][] {
  const groups = new Map<string, TeamTrainingPeriod[]>()
  for (const period of training) {
    const group = groups.get(period.assignmentId)
    if (group) group.push(period)
    else groups.set(period.assignmentId, [period])
  }
  return [...groups.values()]
}

/** The people a training is still waiting for, or was when it was over. */
export function waitingFor(period: TeamTrainingPeriod, members: TeamReport['members']): TeamReport['members'] {
  return members.filter((member) => member.training.some((record) => record.periodId === period.id && (record.status === 'to_do' || record.status === 'not_done')))
}

/** The periods that are open today, the nearest due first. */
export function runningPeriods({ training, today }: Pick<TeamReport, 'training' | 'today'>): TeamTrainingPeriod[] {
  return training.filter((period) => period.dueOn >= today).sort((a, b) => a.dueOn.localeCompare(b.dueOn))
}
