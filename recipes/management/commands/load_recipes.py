import csv
from decimal import Decimal

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from recipes.models import Food, Imperial, Ingredient, MealType, Metric, Recipe, RecipeType


class Command(BaseCommand):
    help = "Load recipes and their ingredients from two CSV files. Run load_foods first."

    def add_arguments(self, parser):
        parser.add_argument("recipes_csv")
        parser.add_argument("ingredients_csv")

    def handle(self, *args, **options):
        with open(options["recipes_csv"], newline="", encoding="utf-8-sig") as f:
            recipe_rows = list(csv.DictReader(f))
        with open(options["ingredients_csv"], newline="", encoding="utf-8-sig") as f:
            ingredient_rows = list(csv.DictReader(f))

        food_ids = dict(Food.objects.values_list("name", "id"))
        meal_types = set(MealType.values)
        recipe_types = set(RecipeType.values)
        imperial_units = set(Imperial.values)
        metric_units = set(Metric.values)

        # Check everything before writing anything
        missing = {r["food"] for r in ingredient_rows if r["food"] not in food_ids}
        if missing:
            raise CommandError(f"{len(missing)} foods not in the database (load foods first): {sorted(missing)[:10]}")
        for r in recipe_rows:
            if r["meal_type"] not in meal_types or r["recipe_type"] not in recipe_types:
                raise CommandError(f"Bad meal or recipe type for recipe: {r['name']}")
        for r in ingredient_rows:
            if r["unit_imperial"] not in imperial_units or r["unit_metric"] not in metric_units:
                raise CommandError(f"Bad unit for ingredient: {r['recipe']} / {r['food']}")

        with transaction.atomic():
            # Recipe names aren't unique in the table, so skip any that already exist with no creator
            existing = set(Recipe.objects.filter(creator__isnull=True).values_list("name", flat=True))
            new_rows = [r for r in recipe_rows if r["name"] not in existing]
            Recipe.objects.bulk_create(
                [
                    Recipe(
                        name=r["name"],
                        meal_type=r["meal_type"],
                        recipe_type=r["recipe_type"],
                        cook_time=int(r["cook_time"]),
                    )
                    for r in new_rows
                ],
                batch_size=1000,
            )

            # MySQL doesn't return ids from bulk_create, so look them up by name
            new_names = {r["name"] for r in new_rows}
            recipe_ids = {
                name: pk
                for pk, name in Recipe.objects.filter(creator__isnull=True).values_list("id", "name")
                if name in new_names
            }

            ingredients = [
                Ingredient(
                    recipe_id=recipe_ids[r["recipe"]],
                    food_id=food_ids[r["food"]],
                    amount_imperial=Decimal(r["amount_imperial"]),
                    unit_imperial=r["unit_imperial"],
                    amount_metric=Decimal(r["amount_metric"]),
                    unit_metric=r["unit_metric"],
                )
                for r in ingredient_rows
                if r["recipe"] in recipe_ids
            ]
            Ingredient.objects.bulk_create(ingredients, batch_size=1000)

        self.stdout.write(
            self.style.SUCCESS(
                f"Added {len(new_rows)} recipes and {len(ingredients)} ingredients. "
                f"{len(recipe_rows) - len(new_rows)} recipes already existed."
            )
        )
