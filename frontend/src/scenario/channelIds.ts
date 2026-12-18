import type { ScenarioType } from '../api/types.ts'

export function tabId(prefix: string, type: ScenarioType): string {
  return `${prefix}-tab-${type}`
}

export function panelId(prefix: string, type: ScenarioType): string {
  return `${prefix}-panel-${type}`
}
