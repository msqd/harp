import { P } from "@msqd/lydia/Components/Typography";
import { Link } from "react-router";
import { linkClassName } from "../shell/linkClassName";

export function NotFoundPage() {
  return (
    <div className="flex flex-col items-start gap-4">
      <P className="max-w-prose">This page does not exist. The address may be mistyped, or the link outdated.</P>
      <Link to="/transactions" className={linkClassName}>
        Go to the transactions
      </Link>
    </div>
  );
}
