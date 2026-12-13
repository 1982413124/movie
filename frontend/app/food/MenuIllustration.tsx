// Printed concessions artwork for menu items without a photograph.
function Drink({ flavor }: { flavor: string }) {
  const [liquid, light] = flavor === "drink-melon-soda" ? ["#158660", "#98db6b"]
    : flavor === "drink-iced-tea" ? ["#a94413", "#ffae29"] : ["#501d18", "#bc591e"];
  return <>
    <path d="M134 86l17-72 24-5" fill="none" stroke="#a9281b" strokeWidth="7" strokeLinejoin="round" />
    <path d="M115 85l-8-66" stroke="#f9eed3" strokeWidth="6" />
    <path d="M78 42q40-12 85 0l-10 107q-33 9-64 0z" fill="#fff6da" />
    <path d="M83 51q38-12 75 0l-9 95q-29 8-56 0z" fill={liquid}/>
    <path d="M100 53q6 80 21 96l-28-4-10-94q37-10 75 0l-1 9z" fill={light} opacity=".7" />
    <ellipse cx="120" cy="51" rx="38" ry="7" fill={light} />
    <g fill="ivory" fillOpacity=".54" stroke="#fff5c8" strokeWidth="1.4">
      <rect x="90" y="48" width="23" height="19" rx="4" transform="rotate(21 101 57)"/>
      <rect x="116" y="48" width="19" height="21" rx="3" transform="rotate(-26 125 59)"/>
      <rect x="136" y="53" width="16" height="19" rx="3" transform="rotate(9 144 62)"/>
      <path d="M94 73l7 64" strokeWidth="4" strokeLinecap="round" />
    </g>
    <path d="M140 71l-10 71 18-3 6-68z" opacity=".17" />
    <path d="M103 90l18-9 18 9-2 27-16 10-16-10z" fill="#fff0cb"/>
    <path d="M116 94l-4 20m17-20-4 20m-11-10 13-1" stroke="#a02a17" strokeWidth="5"/>
    {flavor !== "drink-iced-tea" && <g fill={light}>
      <circle cx="112" cy="76" r="3"/><circle cx="135" cy="127" r="3"/><circle cx="115" cy="135" r="2"/><circle cx="142" cy="88" r="2"/>
    </g>}
  </>;
}

function Carton({ fries }: { fries: boolean }) {
  return <>
    {fries ? Array.from({length:13}, (_, i) =>
      <g key={i} transform={`rotate(${i * 4 - 23} 119 120)`}>
        <path d={`M116 ${16 + i * 17 % 27}h11v79h-11z`} fill={i % 2 ? "#ffe183" : "#ffbf42"} stroke="#d5771d" strokeWidth="2"/>
        <path d="M120 44v24" stroke="#ffedaa" strokeWidth="2" />
      </g>) : Array.from({length:20}, (_, i) =>
      <path key={i} d="M-12 2Q-21-8-8-12Q-2-23 8-12Q23-11 13 4Q12 17 0 11Q-12 16-12 2"
        transform={`translate(${81 + (i % 5) * 19 + i * 5 % 9} ${37 + Math.floor(i / 5) * 12 + i * 7 % 11})`}
        fill={i%3 ? "#fff7d7" : "#ffe090"} stroke="#eaad42" strokeWidth="1.6"/>)}
    <path d="M62 62q57 35 116 0l-14 82q-41 15-88 0z" fill="#bc301d" />
    <path d="M62 62q33 19 73 15l-4 72q-31 3-55-5z" fill="#e3441e" />
    {!fries && <path d="M77 72l11 74m13-68 4 71m18-69-1 69m22-71-5 70m24-76-11 75" stroke="#fff2cf" strokeWidth="10"/>}
    <path d="M62 62q57 35 116 0" stroke="#fcf0cd" fill="none" strokeWidth="5"/>
    {fries && <path d="M120 88l8 17 19 3-14 13 3 17-16-8-17 8 4-17-14-13 19-3z" fill="#ffd675"/>}
  </>;
}

function Snack({ id }: { id: string }) {
  if (id.startsWith("drink-")) return <Drink flavor={id}/>;
  if (id === "fries") return <Carton fries/>;
  if (id === "set-a") return <>
    <g transform="translate(78 15) scale(.84)"><Drink flavor="drink-cola"/></g>
    <g transform="translate(-30 0) rotate(-8 120 110)"><Carton fries={false}/></g>
  </>;
  if (id === "churros") return <g transform="rotate(-29 120 80)">
    {[0,1,2].map(i => <g key={i} transform={`translate(${i*5} ${i*28})`}>
      <rect x="29" y="39" width="170" height="25" rx="12" fill="#9a3d11"/>
      <path d="M42 45h145m-150 8h152" stroke="#f29a31" strokeWidth="5" strokeLinecap="round" strokeDasharray="8 1"/>
      <path d="M42 44h146" stroke="#ffedbd" strokeWidth="3" strokeDasharray="3 8"/>
      <ellipse cx="188" cy="52" rx="10" ry="12" fill="#6a2a12" />
    </g>)}
  </g>;
  if (id === "hot-dog") return <g transform="rotate(-25 120 86)">
    <rect x="25" y="45" width="190" height="85" rx="40" fill="#c56517"/>
    <rect x="23" y="38" width="190" height="60" rx="30" fill="#ffbf4d"/>
    <path d="M39 74q18-20 37 0t37 0 37 0 41 0" fill="none" stroke="#698136" strokeWidth="17"/>
    <rect x="14" y="65" width="212" height="38" rx="19" fill="#a83013"/>
    <rect x="18" y="65" width="204" height="23" rx="12" fill="#cc411e"/>
    <path d="M36 80q13-19 27 0t27 0 27 0 27 0 27 0 27 0" stroke="#ffda43" strokeWidth="6" fill="none" strokeLinecap="round"/>
    <rect x="31" y="92" width="180" height="34" rx="17" fill="#f9a53a"/>
    <path d="M48 99h140" stroke="#ffdf91" strokeWidth="6" strokeLinecap="round" strokeDasharray="4 14"/>
  </g>;
  if (id === "ice-cream") return <>
    <path d="M142 88l39-64q15-14 21 0 2 9-13 14z" fill="#a53e20" />
    <ellipse cx="120" cy="84" rx="63" ry="19" fill="#873218"/>
    <path d="M64 84a44 44 0 0 1 79-37q41-3 36 41l-56 28z" fill="#fff9e4" />
    <path d="M83 53q48-35 58 18 14-17 30-4m-77 24q0-31 31-28" stroke="#f6d490" strokeWidth="5" fill="none" strokeLinecap="round"/>
    <path d="M57 84q64 25 126 0l-17 53q-45 20-91 0z" fill="#a33821"/>
    <path d="M57 84q42 15 86 12l-7 49q-30 4-61-8z" fill="#d74a24"/>
    <path d="M57 84q64 25 126 0" stroke="#fff6e1" strokeWidth="6" fill="none"/>
    <path d="M91 119q30 8 59 0" stroke="#ffde8e" strokeWidth="8" fill="none" strokeDasharray="8 4"/>
  </>;
  return <g transform="rotate(-23 120 82)">
    <rect x="40" y="37" width="166" height="93" rx="5" fill="#46201a"/>
    {Array.from({length:8},(_, i) => <g key={i} transform={`translate(${43+(i%4)*40} ${39+Math.floor(i/4)*40})`}>
      <rect width="38" height="38" fill="#7a3521" rx="4"/>
      <path d="M1 37V1h36l-7 7H8v22z" fill="#b36033" />
      <path d="M9 9h20v20H9z" fill="#8a4329"/>
    </g>)}
    <path d="M35 34h72l-10 88H35z" fill="#b43420"/><path d="M103 34l-10 89" stroke="#ffe29a" strokeWidth="9"/>
  </g>;
}

export default function MenuIllustration({ id }: { id: string }) {
  return <svg viewBox="0 0 240 172" aria-hidden="true">
    <ellipse cx="126" cy="148" rx="80" ry="7" fill="#723915" opacity=".14"/>
    <Snack id={id}/>
  </svg>;
}
