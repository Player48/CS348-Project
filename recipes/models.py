from django.conf import settings
from django.db import models
from django.db.models import F, Q

#ENUMS
class MealType(models.TextChoices):
    BREAKFAST = "breakfast"
    LUNCH = "lunch"
    DINNER = "dinner"
    SNACK = "snack"
    DESSERT = "dessert"

class RecipeType(models.TextChoices):
    SOUP = "soup"
    STEW = "stew"
    SALAD = "salad"
    SANDWICH = "sandwich"
    PASTA = "pasta"
    CASSEROLE = "casserole"
    STIR_FRY = "stir_fry"
    PIZZA = "pizza"
    BOWL = "bowl"
    ROAST = "roast"
    GRILLED = "grilled"
    BREADS = "breads"
    DIP = "dip"
    SAUCE = "sauce"
    SIDE_DISH = "side_dish"
    BEVERAGE = "beverage"
    ALCOHOL = "alcohol"
    OTHER = "other"

class FoodTypes(models.TextChoices):
    DAIRY = "dairy"
    EGGS = "eggs"
    FISH = "fish"
    SHELLFISH = "shellfish"
    TREE_NUTS = "tree_nuts"
    PEANUTS = "peanuts"
    GLUTEN = "gluten"
    SOY = "soy"
    MEAT = "meat"
    POULTRY = "poultry"
    VEGETABLE = "vegetable"
    FRUIT = "fruit"
    GRAIN = "grain"
    SPICE = "spice"
    OIL = "oil"
    SWEETENER = "sweetener"
    OTHER = "other"

class Imperial(models.TextChoices):
    PIECE = "piece"
    BATCH = "batch"
    TSP = "tsp", "tsp"
    TBSP = "tbsp", "tbsp"
    CUP = "cup", "cup"
    OZ = "oz", "oz"
    STICK = "stick"
    LB = "lb", "lb"

class Metric(models.TextChoices):
    PIECE = "piece"
    BATCH = "batch"
    G = "g", "g"
    KG = "kg", "kg"
    ML = "ml", "ml"
    L = "l", "l"

#DB DESIGN
class UserLoc(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    loc = models.CharField(max_length=100)

class Recipe(models.Model):
    name = models.CharField(max_length=255)
    meal_type = models.CharField(max_length=20, choices=MealType.choices)
    cook_time = models.PositiveSmallIntegerField() #minutes
    recipe_type = models.CharField(max_length=20, choices=RecipeType.choices)
    creator = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="recipes")

class Food(models.Model):
    name = models.CharField(max_length=255, unique=True)
    food_type = models.CharField(max_length=20, choices=FoodTypes.choices)

class Allergy(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="allergies")
    food_type = models.CharField(max_length=20, choices=FoodTypes.choices)
    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "food_type"], name="user_allergy")]

class Ingredient(models.Model):
    recipe = models.ForeignKey(Recipe, on_delete=models.CASCADE, related_name="ingredients")
    food = models.ForeignKey(Food, null=True, blank=True, on_delete=models.PROTECT)
    sub_recipe = models.ForeignKey(Recipe, null=True, blank=True, on_delete=models.PROTECT, related_name="used_in")
    amount_imperial = models.DecimalField(max_digits=8, decimal_places=3)
    unit_imperial = models.CharField(max_length=20, choices=Imperial.choices)
    amount_metric = models.DecimalField(max_digits=8, decimal_places=3)
    unit_metric = models.CharField(max_length=20, choices=Metric.choices)
    class Meta:
        constraints = [
            models.CheckConstraint(condition=(Q(food__isnull=False, sub_recipe__isnull=True) | Q(food__isnull=True, sub_recipe__isnull=False)), name = "one_ingredient"),
            models.CheckConstraint(condition=(Q(sub_recipe__isnull=True) | ~Q(sub_recipe=F("recipe"))), name="not_self"),
        ]