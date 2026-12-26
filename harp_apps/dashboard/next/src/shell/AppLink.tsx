import type { LinkComponentType } from "@msqd/lydia/Components/Navigation";
import { Link } from "react-router";

/** lydia's link, followed by the router when its address is a path, by the browser otherwise. */
export const AppLink: LinkComponentType = ({ href, onKeyDown, ...props }) => {
  // lydia 0.13.0: the entries of NavBar's phone menu are Headless UI `DisclosureButton`s, which cancel Enter on a link
  // and only close the menu. The browser keeps the key, and the click it makes of it closes the menu too.
  const keyDown: typeof onKeyDown = (event) => event.key === "Enter" || onKeyDown?.(event);

  return href.startsWith("/") ? (
    <Link to={href} onKeyDown={keyDown} {...props} />
  ) : (
    <a href={href} onKeyDown={keyDown} {...props} />
  );
};
