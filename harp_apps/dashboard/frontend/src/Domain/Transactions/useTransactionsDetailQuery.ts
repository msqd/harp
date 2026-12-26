import { useQuery } from "react-query"

import { ApiError, useApi } from "Domain/Api"
import { retryUnlessRefused } from "Domain/Api/retryUnlessRefused"
import { Transaction } from "Models/Transaction"

export class TransactionNotFoundError extends Error {
  constructor(id?: string) {
    super(`Transaction ${id} not found`)
    this.name = "TransactionNotFoundError"
  }
}

export function useTransactionsDetailQuery(id?: string) {
  const api = useApi()

  return useQuery<Transaction>(
    ["transactions", "detail", id],
    async () => {
      const response = await api.fetch(`/transactions/${id}`).catch((error: unknown) => {
        if (error instanceof ApiError && error.status === 404) throw new TransactionNotFoundError(id)
        throw error
      })
      return (await response.json()) as Transaction
    },
    {
      enabled: !!id,
      retry: (count, error) => !(error instanceof TransactionNotFoundError) && retryUnlessRefused(count, error),
    },
  )
}
