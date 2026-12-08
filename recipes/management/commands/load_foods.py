import csv

from django.core.management.base import BaseCommand

from recipes.models import Food, FoodTypes


class Command(BaseCommand):
    help = "Load foods from a CSV file (columns: name, food_type). Existing names are skipped."

    def add_arguments(self, parser):
        parser.add_argument("csv_path", help="Path to the CSV file")

    def handle(self, *args, **options):
        valid_types = set(FoodTypes.values)
        foods = []
        skipped = 0

        with open(options["csv_path"], newline="", encoding="utf-8-sig") as f:
            for row in csv.DictReader(f):
                name = row["name"].strip()
                food_type = row["food_type"].strip()
                if not name or food_type not in valid_types:
                    skipped += 1
                    continue
                foods.append(Food(name=name, food_type=food_type))

        before = Food.objects.count()
        Food.objects.bulk_create(foods, batch_size=1000, ignore_conflicts=True)
        added = Food.objects.count() - before

        self.stdout.write(
            self.style.SUCCESS(
                f"Added {added} foods. {len(foods) - added} already existed. {skipped} invalid rows skipped."
            )
        )