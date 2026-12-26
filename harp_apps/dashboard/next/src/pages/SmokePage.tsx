import { DefaultLayout } from "@msqd/lydia/Components/Layouts";
import { twMerge } from "tailwind-merge";

const paragraph = "max-w-prose text-sm text-gray-600";

/** The one page of the scaffold: proof that the layout, the theme and the fonts are wired. */
export function SmokePage() {
  return (
    <DefaultLayout title="Dashboard" navBarProps={{ brand: "HARP" }}>
      <p className={twMerge(paragraph, "pt-4")}>The dashboard is being rebuilt on lydia.</p>
    </DefaultLayout>
  );
}
