import { StrictMode } from "react"
import { createRoot } from "react-dom/client"
import { QueryClientProvider } from "react-query"
import { ReactQueryDevtools } from "react-query/devtools"
import { createBrowserRouter } from "react-router"
import { RouterProvider } from "react-router/dom"

import { createQueryClient } from "Domain/Api/createQueryClient"
import GlobalStyles from "Styles/GlobalStyles"

import "./index.css"
import { routes } from "./routes"

const router = createBrowserRouter(routes)
const queryClient = createQueryClient()

// Enable mocking in development using msw server set up for the browser
async function enableMocking() {
  if (process.env.DISABLE_MOCKS == "true" || process.env.NODE_ENV !== "development") {
    return
  }

  const { worker, http, HttpResponse } = await import("./tests/mocks/browser")

  // @ts-expect-error This is a wanted violation of Window type, as it is a special env for browser tests.
  // Propagate the worker and `http` references to be globally available.
  // This would allow to modify request handlers on runtime.
  window.msw = {
    worker,
    http,
    HttpResponse,
  }
  return worker.start()
}

void enableMocking().then(() => {
  createRoot(document.getElementById("root")!).render(
    <StrictMode>
      <QueryClientProvider client={queryClient}>
        <GlobalStyles />
        <RouterProvider router={router} useTransitions={false} />
        <ReactQueryDevtools initialIsOpen={false} />
      </QueryClientProvider>
    </StrictMode>,
  )
})
