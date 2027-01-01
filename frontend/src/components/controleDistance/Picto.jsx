import React from "react";

/** Lot 706 : une action = un large pictogramme rond avec une courte légende (toute la zone se touche). */
export default function Picto({ Icone, legende, couleur = "bg-[#1E90FF]", href, type = "button", ...props }) {
  const classe = "flex w-28 flex-col items-center gap-1 text-center text-xs font-bold leading-tight text-[#0A1E3D] disabled:opacity-40";
  const dessin = (
    <>
      <span className={`grid h-16 w-16 place-items-center rounded-full text-white shadow ${couleur}`}><Icone className="h-8 w-8" aria-hidden="true" /></span>
      {legende}
    </>
  );
  if (href) return <a href={href} download className={classe} {...props}>{dessin}</a>;
  return <button type={type} className={classe} {...props}>{dessin}</button>;
}
