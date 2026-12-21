import Link from "next/link";
import { publicMetadata } from "@/lib/seo";
import { PublicInfo } from "@/components/PublicInfo";

export const metadata = publicMetadata("/account-deletion", "Account Deletion | AGROVERSE AI", "How to deactivate your AGROVERSE AI account and understand retained trade records.");

export default function AccountDeletionPage() {
  return <PublicInfo title="Delete your account" intro="You can deactivate your AGROVERSE AI account from the app or the web privacy controls.">
    <section><h2>From the mobile app</h2><p>Sign in, open More, then Settings and Account privacy and deletion. Enter your current password, review the confirmation and select Delete account.</p></section>
    <section><h2>From the website</h2><p>Open your <Link href="/privacy">account privacy controls</Link>. Sign in if requested, choose Request Account Deletion, enter your current password and confirm.</p></section>
    <section><h2>What happens to your data</h2><p>Your account is deactivated, active profile identifiers are removed, and personal ASK conversations and saved agent memories are deleted. Agreed trade records and audit logs may be retained for legal or accounting obligations. Backups follow the applicable retention schedule. Other organization records may remain with the organization.</p></section>
    <section><h2>Unable to sign in?</h2><p>Use <Link href="/auth/login">sign in</Link> to access password recovery, or visit <Link href="/contact">support</Link> for help. Do not send passwords or sensitive documents in support messages.</p></section>
  </PublicInfo>;
}
