// Illustrations from the existing AGROVERSE web commodity library.
export const commodityImages: Record<string, number> = {
  "wheat": require("../../assets/commodities/commodity-wheat.webp"),
  "urad": require("../../assets/commodities/commodity-urad.webp"),
  "turmeric": require("../../assets/commodities/commodity-turmeric.webp"),
  "turmeric powder": require("../../assets/commodities/commodity-turmeric-powder.webp"),
  "tea": require("../../assets/commodities/commodity-tea.webp"),
  "soybean": require("../../assets/commodities/commodity-soybean.webp"),
  "sesame": require("../../assets/commodities/commodity-sesame.webp"),
  "rice": require("../../assets/commodities/commodity-rice.webp"),
  "rice flour": require("../../assets/commodities/commodity-rice-flour.webp"),
  "potato": require("../../assets/commodities/commodity-potato.webp"),
  "planting seeds": require("../../assets/commodities/commodity-planting-seeds.webp"),
  "pigeon pea": require("../../assets/commodities/commodity-pigeon-pea.webp"),
  "onion": require("../../assets/commodities/commodity-onion.webp"),
  "mung": require("../../assets/commodities/commodity-mung.webp"),
  "mango": require("../../assets/commodities/commodity-mango.webp"),
  "mango pulp": require("../../assets/commodities/commodity-mango-pulp.webp"),
  "maize": require("../../assets/commodities/commodity-maize.webp"),
  "lentil": require("../../assets/commodities/commodity-lentil.webp"),
  "groundnut": require("../../assets/commodities/commodity-groundnut.webp"),
  "ginger": require("../../assets/commodities/commodity-ginger.webp"),
  "garlic": require("../../assets/commodities/commodity-garlic.webp"),
  "cumin": require("../../assets/commodities/commodity-cumin.webp"),
  "coriander": require("../../assets/commodities/commodity-coriander.webp"),
  "coffee": require("../../assets/commodities/commodity-coffee.webp"),
  "chilli": require("../../assets/commodities/commodity-chilli.webp"),
  "chickpea": require("../../assets/commodities/commodity-chickpea.webp"),
  "cashew": require("../../assets/commodities/commodity-cashew.webp"),
  "cardamom": require("../../assets/commodities/commodity-cardamom.webp"),
  "black pepper": require("../../assets/commodities/commodity-black-pepper.webp"),
};
export function commodityImage(title: string): number | undefined {
  const text = title.toLowerCase().replace(/[-_]/g, " ");
  const key = Object.keys(commodityImages).sort((a, b) => b.length - a.length).find(k => text.includes(k));
  if (key) return commodityImages[key];
  if (text.includes("basmati")) return commodityImages.rice;
  return undefined;
}
