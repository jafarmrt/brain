from django.db import migrations
from django.db.models import F, OuterRef, Subquery


def backfill(apps, schema_editor):
    """Lines loaded before 0002 kept only the result; treat it as «مقدار 2»."""
    SalesLine = apps.get_model("warehouse", "SalesLine")
    Product = apps.get_model("warehouse", "Product")
    unit = Product.objects.filter(pk=OuterRef("product_id")).values("uom_id")[:1]
    SalesLine.objects.filter(uom__isnull=True).update(uom_id=Subquery(unit), qty2=F("qty_base"))


class Migration(migrations.Migration):

    dependencies = [("warehouse", "0002_salesline_unit_inputs")]

    operations = [migrations.RunPython(backfill, migrations.RunPython.noop)]
