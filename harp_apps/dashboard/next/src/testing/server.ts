import { setupServer } from "msw/node";

/** No handler by default: each test declares the routes it calls, with `server.use(...)`. */
export const server = setupServer();
