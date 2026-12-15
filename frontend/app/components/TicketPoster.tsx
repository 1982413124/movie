"use client";

import Image from "next/image";
import { useState } from "react";
import CinemaMark from "./CinemaMark";

export default function TicketPoster({ src, title }: { src?: string | null; title: string }) {
  const [failed, setFailed] = useState<string>();
  // The saved draft can outlive an upload. Only load local catalog images.
  const local = typeof src === "string" && /^\/(?:images|api\/cinema\/media)\//.test(src) && !src.includes("..");
  return (
    <div className="ticket-art">
      {local && src !== failed
        ? <Image src={src} unoptimized fill sizes="150px" alt={title + "のポスター"} className="object-cover" onError={() => setFailed(src)} />
        : <CinemaMark />}
    </div>
  );
}
