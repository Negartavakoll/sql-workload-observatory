import { ArrowLeft, SearchX } from "lucide-react";
import { Link } from "react-router-dom";
import { EmptyState } from "../components/AsyncState";

export function NotFoundPage() {
  return (
    <EmptyState
      icon={SearchX}
      title="Page not found"
      description="The route you requested does not exist in this dashboard."
      action={
        <Link className="button button-primary" to="/">
          <ArrowLeft size={15} />
          Back to dashboard
        </Link>
      }
    />
  );
}
