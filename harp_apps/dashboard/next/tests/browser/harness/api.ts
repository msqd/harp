import type { Page } from "@playwright/test";
import { getResponse } from "msw";
import type { RouteName } from "../../../src/testing/handlers";
import { recorded } from "./app";

/** A recorded case answering a route instead of what the seeded dataset does. */
export type Case = [route: RouteName, name: string];

/**
 * Answers the page's requests to the API with what was recorded, as in the unit tests: the preview server has no API.
 * Returns the requests nothing was recorded for, which grows while the page runs.
 */
export async function answerRecorded(page: Page, cases: Case[] = []) {
  const handlers = [...cases.map(([route, name]) => recorded.answer(route, name)), ...recorded.handlers];
  const unanswered: string[] = [];

  await page.route("**/api/**", async (route) => {
    const sent = route.request();
    const request = new Request(sent.url(), {
      method: sent.method(),
      headers: sent.headers(),
      body: sent.postData(),
    });
    const response = await getResponse(handlers, request, { baseUrl: new URL(sent.url()).origin });
    if (!response || response.type === "error") {
      // a handler which refused it says what was recorded and what to do
      unanswered.push((response && recorded.refused.pop()) || `${sent.method()} ${sent.url()}`);
      return route.abort();
    }
    await route.fulfill({
      status: response.status,
      headers: Object.fromEntries(response.headers),
      body: Buffer.from(await response.arrayBuffer()),
    });
  });

  return unanswered;
}
