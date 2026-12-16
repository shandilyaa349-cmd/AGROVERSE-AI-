import { ArticleView } from "@/components/HelpCenter";

export default async function Page({ params }: { params: Promise<{ slug: string }> }) {
  const { slug } = await params;
  return <ArticleView key={slug} slug={slug} />;
}
