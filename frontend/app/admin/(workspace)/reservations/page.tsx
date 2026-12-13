import { requireAdmin } from "@/lib/cinema-server";
import Reservations from "../../components/Reservations";
export default async function ReservationsPage() { const session = await requireAdmin(); return <Reservations csrf={session.csrf_token} />; }
