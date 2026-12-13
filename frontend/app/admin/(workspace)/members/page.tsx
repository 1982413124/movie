import { requireAdmin } from "@/lib/cinema-server";
import { Members } from "../../components/Members";

export default async function Page() {
  await requireAdmin();
  return <Members />;
}
