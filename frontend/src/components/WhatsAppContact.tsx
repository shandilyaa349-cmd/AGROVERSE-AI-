const configuredNumber = (process.env.NEXT_PUBLIC_WHATSAPP_NUMBER || "918521027649").replace(/\D/g, "");

export function WhatsAppContact() {
  if (!/^[1-9]\d{7,14}$/.test(configuredNumber)) return null;

  return (
    <a className="whatsapp-contact" href={`https://wa.me/${configuredNumber}`} target="_blank"
      rel="noopener noreferrer" aria-label="Chat on WhatsApp" title="Chat on WhatsApp">
      <svg viewBox="0 0 24 24" width="30" height="30" fill="none" aria-hidden="true">
        <path d="M20.6 11.8a8.6 8.6 0 0 1-12.9 7.4l-4.5 1.2 1.2-4.4a8.6 8.6 0 1 1 16.2-4.2Z"
          stroke="currentColor" strokeWidth="1.9" strokeLinejoin="round" />
        <path d="M22 16.9v3a2 2 0 0 1-2.2 2 19.7 19.7 0 0 1-8.6-3.1 19.4 19.4 0 0 1-6-6A19.7 19.7 0 0 1 2.1 4.2 2 2 0 0 1 4.1 2h3a2 2 0 0 1 2 1.7c.1 1 .4 2 .7 2.9a2 2 0 0 1-.4 2.1L8.1 10a16 16 0 0 0 6 6l1.3-1.3a2 2 0 0 1 2.1-.4c.9.3 1.9.6 2.9.7a2 2 0 0 1 1.6 1.9Z"
          fill="currentColor" transform="translate(6.1 5.6) scale(.46)" />
      </svg>
    </a>
  );
}
