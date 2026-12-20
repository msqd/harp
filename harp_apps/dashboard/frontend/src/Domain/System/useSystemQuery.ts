import { useQuery } from "react-query"

import { useApi } from "Domain/Api"
import { DevelopmentOnlySetting } from "ui/Components/DevelopmentOnlyWarning"

export function useSystemQuery() {
  const api = useApi()
  return useQuery<{
    version: string
    revision: string
    user?: string | null
    development_only_settings?: DevelopmentOnlySetting[]
    /** `latest` and `latest_patch` are only filled by the backend when newer than the running version. */
    update?: {
      enabled: boolean
      current?: string | null
      latest?: string | null
      latest_patch?: string | null
      checked_at?: string | null
    }
  }>(["system"], () => api.fetch("/system").then((r) => r.json()))
}
