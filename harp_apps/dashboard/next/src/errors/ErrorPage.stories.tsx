import type { Meta, StoryObj } from "@storybook/react-vite";
import { ErrorPage } from "./ErrorPage";

const error = new TypeError("Cannot read properties of undefined (reading 'items')");
// The same on every machine.
error.stack = [
  `${error}`,
  "    at TransactionsPage (http://localhost:5173/next/src/pages/TransactionsPage.tsx:12:34)",
  "    at renderWithHooks (http://localhost:5173/next/node_modules/.vite/deps/react-dom_client.js:5529:24)",
].join("\n");

/** When nothing of the application is left. In the shell, a page which fails is a story of the shell. */
const meta = {
  component: ErrorPage,
  args: { error, className: "min-h-screen", showDetails: false },
} satisfies Meta<typeof ErrorPage>;

export default meta;

type Story = StoryObj<typeof meta>;

export const Default: Story = {};

export const Development: Story = { args: { showDetails: true } };
