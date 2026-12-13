import { requireAdmin } from "@/lib/cinema-server";
import Coupons from "../../components/Coupons";

export default async function Page() {
  const session = await requireAdmin();
  return <Coupons csrf={session.csrf_token} />;
}
