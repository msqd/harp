import { setupServer } from "msw/node";
import { handlers } from "./handlers";

/**
 * Serves the recorded answers of the API (see `handlers.ts`). A test asks for another case with `server.use(answer(...))`
 * or answers something of its own with `server.use(http.get(...))`.
 */
export const server = setupServer(...handlers);
