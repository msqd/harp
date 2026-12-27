import type { Meta, StoryObj } from "@storybook/react-vite";
import { QueryClientProvider } from "@tanstack/react-query";
import { useState } from "react";
import { createMemoryRouter, type RouteObject, RouterProvider } from "react-router";
import { createQueryClient } from "../api/createQueryClient";
import { systemInfoQuery } from "../domain/system";
import { inShell, routes } from "../routes";
import anonymous from "../testing/fixtures/system/info/anonymous";
import success from "../testing/fixtures/system/info/success";
import upToDate from "../testing/fixtures/system/info/up-to-date";
import { recordedFetch } from "../testing/recordedFetch";

interface ApplicationProps {
  path: string;
  system: Apps.Dashboard.System;
  pages?: RouteObject[];
}

/** The application at an address, the instance being what the API answered in one of its recorded cases. */
function Application({ path, system, pages = routes }: ApplicationProps) {
  const [{ client, router }] = useState(() => {
    const client = createQueryClient();
    client.setQueryDefaults(systemInfoQuery.queryKey, { staleTime: Number.POSITIVE_INFINITY });
    client.setQueryData(systemInfoQuery.queryKey, system);
    return { client, router: createMemoryRouter(pages, { initialEntries: [path] }) };
  });
  return (
    <QueryClientProvider client={client}>
      <RouterProvider router={router} />
    </QueryClientProvider>
  );
}

const meta = {
  component: Application,
  args: { path: "/transactions" },
  // The page inside asks for its list.
  beforeEach: recordedFetch,
} satisfies Meta<typeof Application>;

export default meta;

type Story = StoryObj<typeof meta>;

export const NewVersion: Story = { args: { system: success.body } };

export const UpToDate: Story = { args: { system: upToDate.body } };

export const Anonymous: Story = { args: { system: anonymous.body } };

export const NotFound: Story = { args: { path: "/nowhere", system: success.body } };

function Broken(): never {
  throw new Error("This page always fails.");
}

export const PageFailed: Story = {
  args: {
    system: success.body,
    pages: inShell([{ path: "transactions", element: <Broken />, handle: { title: "Transactions" } }]),
  },
};
