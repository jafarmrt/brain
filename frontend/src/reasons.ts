// Puts the split of a sales change into words. The numbers come from the API (metrics/drivers.py).
import type { ChangeSplit } from "./api";
import { percent } from "./format";

type Reason = "price" | "quantity" | "range";

const UP: Record<Reason, string> = {
  price: "رشد فروش بیشتر از بالا رفتن قیمت است",
  quantity: "رشد فروش بیشتر از فروختن مقدار بیشتر است",
  range: "رشد فروش بیشتر از کالاهای تازه است",
};
const DOWN: Record<Reason, string> = {
  price: "افت فروش بیشتر از پایین آمدن قیمت است",
  quantity: "افت فروش بیشتر از کم شدن مقدار است",
  range: "افت فروش بیشتر از کالاهایی است که دیگر فروش ندارند",
};
const SAME = 1; // percent; smaller changes are not worth a reason

function moved(change: number | null, more: string, less: string, same: string): string | null {
  if (change === null) return null;
  if (Math.abs(change) < 0.5) return same;
  return `${percent(Math.abs(change), 0)} ${change > 0 ? more : less}`;
}

/** A verdict and the evidence for it. */
export function explainChange(total: ChangeSplit): { title: string; detail: string } {
  const { effects, change, change_pct } = total;
  const price = moved(total.price_change_pct, "گران‌تر", "ارزان‌تر", "هم‌قیمت");
  const quantity = moved(total.quantity_change_pct, "بیشتر", "کمتر", "برابر");
  const detail = price && quantity ? `کالاهایی که در هر دو سال فروخته‌ایم ${price} شده‌اند و مقدار فروششان ${quantity === "برابر" ? "برابر پارسال" : `${quantity} از پارسال`} است.` : "";
  if (total.previous <= 0) return { title: "پارسال در این دوره فروشی برای مقایسه نبود", detail };
  if (change_pct !== null && Math.abs(change_pct) < SAME) return { title: "فروش تقریباً برابر پارسال است", detail };
  const size: Record<Reason, number> = {
    price: effects.price, quantity: effects.quantity + effects.mix, range: effects.new + effects.gone + effects.other,
  };
  const direction = Math.sign(change);
  const main = (Object.keys(size) as Reason[]).reduce((a, b) => (size[b] * direction > size[a] * direction ? b : a));
  if (change > 0 && main === "price" && (total.quantity_change_pct ?? 0) <= -SAME) {
    return { title: "فروش ریالی بیشتر شده، ولی مقدار فروش کمتر", detail };
  }
  if (change < 0 && main === "quantity" && (total.price_change_pct ?? 0) >= SAME) {
    return { title: "با وجود قیمت‌های بالاتر، فروش افت کرده است", detail };
  }
  return { title: (direction > 0 ? UP : DOWN)[main], detail };
}
