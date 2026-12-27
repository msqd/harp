import type { Meta, StoryObj } from "@storybook/react-vite";
import { QueryClientProvider } from "@tanstack/react-query";
import { useState } from "react";
import { createMemoryRouter, RouterProvider } from "react-router";
import { createQueryClient } from "../api/createQueryClient";
import { recordedFetch } from "../testing/recordedFetch";
import { TransactionsPage } from "./TransactionsPage";

/** The page at an address, the API answering what it did when the fixtures were recorded. */
function Page({ address }: { address: string }) {
  const [{ client, router }] = useState(() => ({
    client: createQueryClient(),
    router: createMemoryRouter([{ path: "/transactions", element: <TransactionsPage /> }], {
      initialEntries: [address],
    }),
  }));
  return (
    <QueryClientProvider client={client}>
      <RouterProvider router={router} />
    </QueryClientProvider>
  );
}

const meta = {
  component: Page,
  parameters: { layout: "padded" },
  beforeEach: recordedFetch,
} satisfies Meta<typeof Page>;

export default meta;

type Story = StoryObj<typeof meta>;

/** Page 1, every special state among its rows. */
export const Default: Story = { args: { address: "/transactions" } };

export const SecondPage: Story = { args: { address: "/transactions?page=2" } };

export const EmptySearch: Story = { args: { address: "/transactions?search=zzz" } };

export const BadRequest: Story = { args: { address: "/transactions?page=nope" } };

export const Filtered: Story = {
  args: { address: "/transactions?endpoint=orders&method=POST&method=PUT&status=2xx&tag=env%3Astaging&tpdexmin=93" },
};

export const RefusedFilter: Story = { args: { address: "/transactions?tag=env" } };
