"""Read-only, typed storefront tools. Identity never comes from model arguments."""
import asyncio
from dataclasses import dataclass, field

from pydantic import Field, ValidationError
from sqlalchemy.exc import OperationalError, TimeoutError as PoolTimeout

from app.agent.model import Circuit
from app.agent.protocol import Input
from app.retrieval.models import RetrievalUnavailable
from app.schemas.catalog import CouponLookup, OrderCode, ProductCode, Search
from app.schemas.orders import OrderPagination
from app.schemas.retrieval import RetrievalQuery
from app.schemas.shopping import Application, Compare, Quote
from app.services import catalog, orders, shopping


class ProductID(Input):
    product_id: ProductCode


class OrderID(Input):
    order_id: OrderCode


class SaleDraft(Application):
    order_id: OrderCode


class SearchArgs(Search):
    page_size: int = Field(default=4, ge=1, le=6)


class OrderArgs(OrderPagination):
    page_size: int = Field(default=4, ge=1, le=6)


class RetrieveArgs(RetrievalQuery):
    limit: int = Field(default=3, ge=1, le=5)


TOOLS = {
    "search_products": (SearchArgs, "精确查询现售商品，支持含端点价格、类目、标签、规格和排序。"),
    "product_detail": (ProductID, "按 P 编号核对规格、价格、库存、卖点和模拟评价。"),
    "coupons": (CouponLookup, "查询适用优惠券，传入消费金额可计算差额。"),
    "compare_products": (Compare, "按顺序比较2至4件商品及其规格、优势和取舍。"),
    "quote_coupons": (Quote, "按商品和数量确定性试算叠券最优组合、折扣和应付。"),
    "my_favorites": (Input, "读取本人收藏。"),
    "after_sale_status": (OrderID, "读取本人订单的模拟售后进度和可申请类型。"),
    "prepare_after_sale": (SaleDraft, "依本人申请意愿准备草稿，由用户在界面核实提交。"),
    "my_orders": (OrderArgs, "分页读取当前登录用户的订单摘要。"),
    "order_detail": (OrderID, "按 TB 订单号读取当前用户的物流和成交快照。"),
    "retrieve": (RetrieveArgs, "混合检索商品场景或知识原文。政策用 knowledge，语义推荐用 product 并传明确预算。"),
}
ALLOWED = {"guide": ("search_products", "product_detail", "retrieve", "my_favorites", "compare_products"),
           "pricing": ("search_products", "product_detail", "coupons", "retrieve", "compare_products", "quote_coupons"),
           "support": ("my_orders", "order_detail", "retrieve", "after_sale_status", "prepare_after_sale")}


def specifications(expert):
    return [{"type": "function", "function": {"name": name, "description": TOOLS[name][1],
            "parameters": TOOLS[name][0].model_json_schema()}} for name in ALLOWED[expert]]


@dataclass
class Outcome:
    status: str
    data: dict = field(default_factory=dict)
    # Sources are attached by application code. The model can select only returned IDs.
    sources: dict = field(default_factory=dict)


def product_card(row):
    return {k: row[k] for k in ("id", "name", "category", "price", "stock")}


class StoreTools:
    def __init__(self, sessions, cache, retrieval):
        self.sessions, self.cache, self.retrieval = sessions, cache, retrieval
        self.circuits = {name: Circuit() for name in TOOLS}

    async def execute(self, expert, call, user_id):
        name = call.function.name
        if name not in ALLOWED[expert]:
            return Outcome("invalid", {"detail": "该专家不能使用此工具"})
        try:
            args = TOOLS[name][0].model_validate_json(call.function.arguments)
        except ValidationError as exc:
            fields = [list(e["loc"]) for e in exc.errors()][:6]
            return Outcome("invalid", {"detail": "请校正工具参数", "fields": fields})
        circuit = self.circuits[name]
        if circuit.open():
            return Outcome("unavailable", {"detail": "工具暂时熔断"})
        for attempt in (1, 2):
            try:
                async with asyncio.timeout(12):
                    result = await self._read(name, args, user_id)
                circuit.success()
                return result
            except shopping.Missing as exc:
                return Outcome("not_found", {"detail": str(exc)})
            except shopping.Conflict as exc:
                return Outcome("invalid", {"detail": str(exc)})
            except (TimeoutError, OperationalError, PoolTimeout, RetrievalUnavailable, OSError):
                circuit.failed()
                if attempt == 2 or circuit.open():
                    return Outcome("unavailable", {"detail": "查询暂时不可用"})
                await asyncio.sleep(0.1)

    async def _read(self, name, args, user_id):
        if name == "retrieve":
            found = await self.retrieval.search(args)
            items = [r.model_dump(mode="json") for r in found.items]
            sources = {}
            for r in items:
                ref = r["source_id"]
                source = {"id": ref, "citation": r["citation"], "title": r["title"], "excerpt": r["excerpt"]}
                if r["kind"] == "product":
                    source["card"] = {"id": ref, "name": r["title"], "price": r["price"],
                                      "stock": r["stock"], "category": r["category"]}
                sources[ref] = source
            return Outcome(found.status, {"items": items}, sources)
        async with self.sessions() as db:
            if name == "my_favorites":
                rows = [p.model_dump(mode="json") for p in await shopping.favorites(db, user_id, 12)]
                return Outcome("ok" if rows else "no_match", {"items": rows},
                               {p["id"]: {"id": p["id"], "card": product_card(p)} for p in rows})
            if name == "compare_products":
                rows = [v.model_dump(mode="json") for v in await shopping.compare(db, args)]
                return Outcome("ok", {"items": rows}, {r["product"]["id"]: {
                    "id": r["product"]["id"], "card": product_card(r["product"]), "comparison": r} for r in rows})
            if name == "quote_coupons":
                quote = (await shopping.quote(db, args)).model_dump(mode="json")
                return Outcome("ok", quote, {args.product_id: {"id": args.product_id, "quote": quote}})
            if name in ("after_sale_status", "prepare_after_sale"):
                status = await shopping.sale_status(db, user_id, args.order_id)
                data = status.model_dump(mode="json")
                src = {"id": args.order_id, "sale": data}
                if name == "prepare_after_sale":
                    if args.kind not in status.available:
                        return Outcome("invalid", {"detail": "当前订单不支持此申请", "status": data})
                    src["action"] = {"type": "after_sale", "order_id": args.order_id,
                                     "kind": args.kind, "reason": args.reason}
                    data["draft"] = src["action"]
                return Outcome("ok", data, {args.order_id: src})
            if name == "search_products":
                result = await catalog.search_products(db, args)
                data = result.model_dump(mode="json")
                return Outcome(result.status, data, {r["id"]: {"id": r["id"], "card": product_card(r), "product": r}
                                                     for r in data["items"]})
            if name == "product_detail":
                item = await catalog.get_product_detail(db, args.product_id, self.cache)
                if item is None:
                    return Outcome("not_found")
                row = item.model_dump(mode="json")
                return Outcome("ok", row, {row["id"]: {"id": row["id"], "card": product_card(row), "product": row}})
            if name == "coupons":
                rows = [r.model_dump(mode="json") for r in await catalog.list_coupons(db, args)]
                return Outcome("ok" if rows else "no_match", {"items": rows},
                               {r["id"]: {"id": r["id"], "coupon": r} for r in rows})
            if name == "my_orders":
                result = (await orders.list_orders(db, user_id, args)).model_dump(mode="json")
                return Outcome("ok" if result["items"] else "no_match", result,
                               {r["id"]: {"id": r["id"], "order": r} for r in result["items"]})
            order = await orders.get_order(db, user_id, args.order_id)
            if order is None:
                return Outcome("not_found", {"detail": "订单不存在"})
            row = order.model_dump(mode="json")
            return Outcome("ok", row, {row["id"]: {"id": row["id"], "order": row}})
