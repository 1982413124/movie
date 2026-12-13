import { requireAdmin } from "@/lib/cinema-server";
import CatalogImages from "../../components/CatalogImages";

export default async function Page() {
  const session = await requireAdmin();
  return <CatalogImages csrf={session.csrf_token} kind="banners" />;
}
