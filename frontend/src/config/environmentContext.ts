import { createContext, use } from 'react'
import type { EnvironmentConfig } from './env.ts'

/** The environment this build is (VITE_ENVIRONMENT, validated by parseEnv). Null where none was provided. */
export const EnvironmentContext = createContext<EnvironmentConfig | null>(null)

export function useEnvironment(): EnvironmentConfig | null {
  return use(EnvironmentContext)
}
