import { Link, type LinkProps } from "react-router-dom";

import type { PageKey } from "../api";
import { useApp } from "../context";

/** A link to a page, or only its content when the page is not open to this person. */
export function PageLink({ page, children, ...props }: LinkProps & { page: PageKey }) {
  const { can } = useApp();
  if (can(page)) return <Link {...props}>{children}</Link>;
  return <span className={`${props.className ?? ""} no-link`}>{children}</span>;
}
