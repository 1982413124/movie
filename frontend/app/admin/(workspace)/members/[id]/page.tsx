import { notFound } from "next/navigation";
import { requireAdmin } from "@/lib/cinema-server";
import { MemberDetail } from "../../../components/Members";

export default async function Page({params}: {params: Promise<{id:string}>}) {
  const session = await requireAdmin();
  const {id} = await params;
  if (!/^[1-9]\d{0,9}$/.test(id)) notFound();
  return <MemberDetail id={id} csrf={session.csrf_token} />;
}
