import type { Meta, StoryObj } from "@storybook/react-vite";
import { TransactionsPage } from "./TransactionsPage";

const meta = { component: TransactionsPage, parameters: { layout: "padded" } } satisfies Meta<typeof TransactionsPage>;

export default meta;

export const Default: StoryObj<typeof meta> = {};
