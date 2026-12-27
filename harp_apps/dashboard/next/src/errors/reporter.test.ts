import { expect, test, vi } from "vitest";
import { createErrorReporter } from "./reporter";

const dsn = "https://key@sentry.example.com/1";
const system = { version: "1.2.3", sentry_dsn: dsn };

function reporter() {
  const sent: unknown[] = [];
  const createSender = vi.fn((_dsn: string, _version: string) => (error: unknown) => {
    sent.push(error);
  });
  const load = vi.fn(async () => ({ createSender }));
  return { sent, createSender, load, ...createErrorReporter(load) };
}

test("loads what sends errors once told where to, and only once", async () => {
  const { load, createSender, connect } = reporter();
  expect(load).not.toHaveBeenCalled();

  connect(system);
  connect(system);
  await vi.waitFor(() => expect(createSender).toHaveBeenCalled());

  expect(load).toHaveBeenCalledOnce();
  expect(createSender.mock.calls).toEqual([[dsn, "1.2.3"]]);
});

test("without a DSN, loads and sends nothing", async () => {
  const { load, sent, connect, report } = reporter();

  report(new Error("early"));
  connect({ version: "1.2.3" });
  await Promise.resolve();

  expect(load).not.toHaveBeenCalled();
  expect(sent).toEqual([]);
});

test("sends the errors of before it was ready, then the next ones, in order", async () => {
  const { sent, connect, report } = reporter();
  const [first, second, third] = [new Error("first"), new Error("second"), new Error("third")];

  report(first);
  connect(system);
  report(second);
  await vi.waitFor(() => expect(sent).toHaveLength(2));
  report(third);

  expect(sent).toEqual([first, second, third]);
});

const sameError = () => {
  const error = new Error("again");
  error.stack = "Error: again\n    at Page (http://localhost/next/assets/index.js:1:1)";
  return error;
};

test("sends the same error once, thrown before or after it was ready", async () => {
  const { sent, connect, report } = reporter();

  for (let i = 0; i < 50; i++) report(sameError());
  connect(system);
  await vi.waitFor(() => expect(sent).toHaveLength(1));
  for (let i = 0; i < 50; i++) report(sameError());

  expect(sent).toHaveLength(1);
});

test("sends two errors which say the same, thrown from two places", async () => {
  const { sent, connect, report } = reporter();
  const [here, there] = [sameError(), sameError()];
  there.stack = "Error: again\n    at Other (http://localhost/next/assets/index.js:2:2)";

  connect(system);
  report(here);
  report(there);

  await vi.waitFor(() => expect(sent).toEqual([here, there]));
});

test("sends ten errors at most, however different", async () => {
  const { sent, connect, report } = reporter();

  for (let i = 0; i < 50; i++) report(new Error(`error ${i}`));
  connect(system);
  await vi.waitFor(() => expect(sent.length).toBeGreaterThan(0));
  for (let i = 50; i < 100; i++) report(new Error(`error ${i}`));

  expect(sent).toHaveLength(10);
});

test("when it cannot be loaded, reports go nowhere and it is not tried again", async () => {
  const load = vi.fn(() => Promise.reject(new TypeError("Failed to fetch dynamically imported module")));
  const { connect, report } = createErrorReporter(load);

  report(new Error("early"));
  connect(system);
  await vi.waitFor(() => expect(load).toHaveBeenCalled());
  connect(system);
  report(new Error("late"));

  expect(load).toHaveBeenCalledOnce();
});

test("a sender which fails does not fail the page", async () => {
  const createSender = () => () => {
    throw new Error("the sender");
  };
  const { connect, report } = createErrorReporter(async () => ({ createSender }));
  report(new Error("early"));
  connect(system);
  await Promise.resolve();

  expect(() => report(new Error("late"))).not.toThrow();
});

test("anything can be thrown", async () => {
  const { sent, connect, report } = reporter();
  const undescribable = Object.create(null);

  for (const thrown of ["text", null, undefined, undescribable]) report(thrown);
  connect(system);

  await vi.waitFor(() => expect(sent).toEqual(["text", null, undefined, undescribable]));
});
