import type { MyTraining, TeamTrainingPeriod } from '../../api/types.ts'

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
