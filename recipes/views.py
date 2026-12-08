from django.contrib.auth import get_user_model, login, logout
from django.contrib.auth.decorators import login_required
from django.db import transaction, connection
from django.http import Http404
from django.shortcuts import render, redirect
from .models import FoodTypes, MealType, RecipeType, UserLoc, Allergy, Food, Recipe, Imperial, Metric, Ingredient
import pycountry, pint

LOCATIONS = sorted(c.name for c in pycountry.countries)
User = get_user_model()
ureg = pint.UnitRegistry()
Unit_Converter = {
    "tsp": "ml", "tbsp" : "ml", "cup" : "ml", "oz" : "g", "lb" : "g", "ml": "cup", "l": "cup",
    "g": "oz", "kg": "lb",
}

Imperial_Locations = {
    "United States",
    "Puerto Rico",
    "Guam",
    "American Samoa",
    "Northern Mariana Islands",
    "Virgin Islands, U.S.",
    "United States Minor Outlying Islands",
    "Liberia",
    "Myanmar",
}

def register(request):
    context = {
        "food_types": FoodTypes.choices,
        "countries": LOCATIONS,
    }
    if request.method == "POST":
        username = request.POST.get("username", "").strip()
        password = request.POST.get("password", "")
        location = request.POST.get("location", "")
        allergies = set(request.POST.getlist("allergies"))
        valid_types = {value for value, label in FoodTypes.choices}
        if not username or not password:
            context["error"] = "You must enter a Username and a Password"
        elif location not in LOCATIONS:
            context["error"] = "Enter a valid location"
        elif not allergies <= valid_types:
            context["error"] = "Invalid allergy choice"
        elif User.objects.filter(username=username).exists():
            context["error"] = "That Username is taken"
        elif len(username) > 148:
            context["error"] = "Choose a shorter username"
        else:
            with transaction.atomic():
                user = User.objects.create_user(username=username, password=password)
                login(request, user)
                UserLoc.objects.create(user=user, loc=location)
                Allergy.objects.bulk_create([Allergy(user=user, food_type=t) for t in allergies])
            return redirect("home")
    return render(request, "register.html", context)

@login_required
def home(request):
    ingreds = [int(i) for i in request.GET.getlist("ingredient") if i.isdigit()]
    ingred_marker = "%s, " * len(ingreds)
    ingred_marker = ingred_marker[:-2]
    meal_type = request.GET.get("meal_type")
    if meal_type not in MealType.values:
        meal_type = None
    recipe_types = [i for i in request.GET.getlist("recipe_type") if i in RecipeType.values]
    rt_marker = "%s, " * len(recipe_types)
    rt_marker = rt_marker[:-2]
    cook_time = request.GET.get("max_cook_time", "")
    if not cook_time.isdigit():
        cook_time = ""
    filter_query = f"""
        SELECT *
        FROM recipes_recipe
        WHERE id NOT IN (
            SELECT i.recipe_id
            FROM recipes_ingredient i
            JOIN recipes_food f ON f.id = i.food_id
            WHERE food_type IN (
                SELECT a.food_type
                FROM recipes_allergy a
                WHERE {request.user.id} = a.user_id
            ) 
        )
    """
    params = []
    if ingreds:
        filter_query += f"""
        AND id IN (
            SELECT i.recipe_id
            FROM recipes_ingredient i
            WHERE i.food_id IN ({ingred_marker})
            GROUP BY i.recipe_id
            HAVING COUNT(DISTINCT i.food_id) = %s
        )
        """
        params.extend(ingreds)
        params.append(len(ingreds))
    if meal_type:
        filter_query += """
        AND meal_type = %s
        """
        params.append(meal_type)
    if recipe_types:
        filter_query += f"""
        AND recipe_type IN ({rt_marker})
        """
        params.extend(recipe_types)
    if cook_time:
        filter_query += """
        AND cook_time <= %s
        """
        params.append(cook_time)
    filter_query += "ORDER BY name"
    context = {
        "meal_types": MealType.choices,
        "recipe_types": RecipeType.choices,
        "selected_ingredients": ingreds,
        "selected_recipe_types": recipe_types,
        "foods" : Food.objects.raw(f"""
            SELECT id, name
            FROM recipes_food
            WHERE food_type NOT IN (
                SELECT a.food_type
                FROM recipes_allergy a
                WHERE {request.user.id} = a.user_id
            )
        """),
        "recipes" : Recipe.objects.raw(filter_query, params),
    }
    return(render(request, "home.html", context))

@login_required
def create_recipe(request):
    isMetric = True
    unit_list = Metric
    User_Loc = UserLoc.objects.raw(f"""
        SELECT id, loc
        FROM recipes_userloc
        WHERE user_id = {request.user.id}
    """
    )
    User_Loc = list(User_Loc)[0].loc
    if User_Loc in Imperial_Locations:
        isMetric = False
        unit_list = Imperial
    if isMetric:
        context = {
            "meal_types": MealType.choices,
            "recipe_types": RecipeType.choices,
            "foods" : Food.objects.raw(f"""
                SELECT id, name
                FROM recipes_food
            """),
            "units": Metric.choices,
        }
    else:
        context = {
            "meal_types": MealType.choices,
            "recipe_types": RecipeType.choices,
            "foods" : Food.objects.raw(f"""
                SELECT id, name
                FROM recipes_food
            """),
            "units": Imperial.choices,
        }
    if request.method == "POST":
        name = request.POST.get("name", "").strip()
        meal_type = request.POST.get("meal_type", "")
        recipe_type = request.POST.get("recipe_type", "")
        cook_time = request.POST.get("cook_time", "")
        ingredients = [int(i) for i in request.POST.getlist("ingredients") if i.isdigit()]
        ingredients = set(ingredients)
        valid_ids = set()
        ingred_amount = {f: request.POST.get(f"amount_{f}", "") for f in ingredients}
        ingred_units = {f: request.POST.get(f"unit_{f}", "") for f in ingredients}
        if ingredients:
            ingred_marker =  "%s, " * len(ingredients)
            ingred_marker = ingred_marker[:-2]
            valid_ids = {i.id for i in Food.objects.raw(f"""
                SELECT id, name
                FROM recipes_food
                WHERE id IN ({ingred_marker})
            """, list(ingredients))} 
        if not name:
            context["error"] = "Enter a name for the recipe"
        elif not meal_type:
            context["error"] = "Enter a Meal Type"
        elif not recipe_type:
            context["error"] = "Enter a Recipe Type"
        elif not cook_time:
            context["error"] = "Enter a cook time"
        elif not cook_time.isdigit():
            context["error"] = "Enter a numerical cook time"
        elif int(cook_time) > 64800:
            context["error"] = "There is no way your recipe takes more than 45 days to cook"
        elif not ingredients:
            context["error"] = "Choose at least one ingredient"
        elif not ingredients <= valid_ids:
            context["error"] = "Invalid ingredient choice"
        elif not all(i.replace(".", "", 1).isdigit() and float(i) > 0 for i in ingred_amount.values()):
            context["error"] = "Enter a valid numerical entry"
        elif not all(i in unit_list.values for i in ingred_units.values()):
            context["error"] = "Choose a valid unit"
        elif not recipe_type in RecipeType.values:
            context["error"] = "Choose a valid recipe type"
        elif len(name) > 255:
            context["error"] = "Choose a shorter recipe name"
        elif not meal_type in MealType.values:
            context["error"] = "Choose a valid meal type"
        else:
            with transaction.atomic():
                with connection.cursor() as cursor:
                    cursor.execute(
                        """
                        INSERT INTO recipes_recipe (name, meal_type, recipe_type, cook_time, creator_id)
                        VALUES (%s, %s, %s, %s, %s)
                        """,
                        [name, meal_type, recipe_type, cook_time, request.user.id],
                    )
                    recipe_id = cursor.lastrowid
                    rows = []
                    for i in ingredients:
                        amount = float(ingred_amount[i])
                        unit = ingred_units[i]
                        if unit == "batch" or unit == "piece":
                            amount_imperial = amount
                            amount_metric = amount
                            unit_imperial = unit
                            unit_metric = unit
                        elif unit == "stick":
                            amount_imperial = amount
                            amount_metric = amount * 113
                            unit_imperial = "stick"
                            unit_metric = "g"
                        elif isMetric:
                            amount_metric = amount
                            unit_metric = unit
                            unit_imperial = Unit_Converter[unit]
                            amount_imperial = round((amount * ureg(unit)).to(unit_imperial).magnitude)
                        else:
                            amount_imperial = amount
                            unit_imperial = unit
                            unit_metric = Unit_Converter[unit]
                            amount_metric = round((amount * ureg(unit)).to(unit_metric).magnitude)
                        rows.append((recipe_id, i, amount_imperial, amount_metric, unit_imperial, unit_metric))
                    cursor.executemany(
                        """
                        INSERT INTO recipes_ingredient (recipe_id, food_id, amount_imperial, amount_metric, unit_imperial, unit_metric)
                        VALUES (%s, %s, %s, %s, %s, %s)
                        """,
                        rows
                    )
            return(redirect("home"))
    return(render(request, "create_recipe.html", context))

@login_required
def recipe_detail(request, recipe_id):
    isMetric = True
    User_Loc = UserLoc.objects.raw(f"""
        SELECT id, loc
        FROM recipes_userloc
        WHERE user_id = {request.user.id}
    """
    )
    User_Loc = list(User_Loc)[0].loc
    if User_Loc in Imperial_Locations:
        isMetric = False
    if isMetric:
        ingredients = """
        SELECT i.id, i.amount_metric as amount, i.unit_metric as unit, f.name, f.food_type
        FROM recipes_ingredient i
        JOIN recipes_food f ON f.id = i.food_id
        WHERE i.recipe_id = %s
        """
    else:
        ingredients = """
        SELECT i.id, i.amount_imperial as amount, i.unit_imperial as unit, f.name, f.food_type
        FROM recipes_ingredient i
        JOIN recipes_food f ON f.id = i.food_id
        WHERE i.recipe_id = %s
        """
    recipe = Recipe.objects.raw("""
            SELECT *
            FROM recipes_recipe
            WHERE id = %s
            """,
            [recipe_id]
        )
    if not recipe:
        raise Http404
    context = {
        "recipe" : recipe[0],
        "ingredients" : Ingredient.objects.raw(ingredients, [recipe_id])
    }
    return(render(request, "recipe_detail.html", context))

@login_required
def account(request):
    u_allergy = [a.food_type for a in Allergy.objects.raw(f"""
        SELECT id, food_type
        FROM recipes_allergy
        WHERE user_id = {request.user.id}
    """
    )]
    context = {
        "food_types": FoodTypes.choices,
        "countries": LOCATIONS,
        "location": list(UserLoc.objects.raw(f"""
            SELECT id, loc
            FROM recipes_userloc
            WHERE user_id = {request.user.id}
        """
        ))[0].loc,
        "allergies": [FoodTypes(v).label for v in u_allergy],
        "selected_allergies": u_allergy,
        "recipes": Recipe.objects.raw(f"""
            SELECT *
            FROM recipes_recipe
            WHERE creator_id = {request.user.id}
            ORDER BY name
        """
        ),
    }
    if request.method == "POST":
        action = request.POST.get("action", "")
        if action == "delete_account":
            with transaction.atomic():
                user = request.user
                Allergy.objects.filter(user=user).delete()
                UserLoc.objects.filter(user=user).delete()
                logout(request)
                user.delete()
            return redirect("login")
        elif action == "edit_profile":
            username = request.POST.get("username", "").strip()
            location = request.POST.get("location", "")
            allergies = set(request.POST.getlist("allergies"))
            valid_types = {value for value, label in FoodTypes.choices}
            if not username:
                context["error"] = "You must have a Username"
            elif location not in LOCATIONS:
                context["error"] = "Enter a valid location"
            elif not allergies <= valid_types:
                context["error"] = "Invalid allergy choice"
            elif User.objects.filter(username=username).exclude(id=request.user.id).exists():
                context["error"] = "That Username is taken"
            elif len(username) > 148:
                context["error"] = "Choose a shorter username"
            else:
                with transaction.atomic():
                    request.user.username = username
                    request.user.save()
                    UserLoc.objects.filter(user=request.user).update(loc=location)
                    Allergy.objects.filter(user=request.user).delete()
                    Allergy.objects.bulk_create([Allergy(user=request.user, food_type=t) for t in allergies])
                return redirect("account")
        elif action == "delete_recipe":
            recipe_id = request.POST.get("recipe_id", "")
            if recipe_id.isdigit():
                with transaction.atomic():
                    with connection.cursor() as cursor:
                        cursor.execute(
                            """
                            DELETE FROM recipes_ingredient
                            WHERE recipe_id IN (
                                SELECT id 
                                FROM recipes_recipe 
                                WHERE id = %s AND creator_id = %s
                            )
                            """,
                            [recipe_id, request.user.id],
                        )
                        cursor.execute(
                            """
                            DELETE FROM recipes_recipe
                            WHERE id = %s AND creator_id = %s
                            """,
                            [recipe_id, request.user.id],
                        )
            return(redirect("account"))
    return(render(request, "account.html", context))

@login_required
def edit_recipe(request, recipe_id):
    found = list(Recipe.objects.raw("""
        SELECT *
        FROM recipes_recipe
        WHERE id = %s AND creator_id = %s
    """, [recipe_id, request.user.id]))
    if not found:
        raise Http404
    recipe = found[0]
    isMetric = True
    unit_list = Metric
    User_Loc = UserLoc.objects.raw(f"""
        SELECT id, loc
        FROM recipes_userloc
        WHERE user_id = {request.user.id}
    """
    )
    User_Loc = list(User_Loc)[0].loc
    if User_Loc in Imperial_Locations:
        isMetric = False
        unit_list = Imperial
    if isMetric:
        ingreds = list(Ingredient.objects.raw("""
            SELECT id, food_id, amount_metric as amount, unit_metric as unit
            FROM recipes_ingredient
            WHERE recipe_id = %s
        """, [recipe_id]))
        context = {
            "recipe": recipe,
            "meal_types": MealType.choices,
            "recipe_types": RecipeType.choices,
            "foods" : Food.objects.raw(f"""
                SELECT id, name
                FROM recipes_food
            """),
            "units": Metric.choices,
            "selected_ids": [i.food_id for i in ingreds],
            "existing": ingreds,
        }
    else:
        ingreds = list(Ingredient.objects.raw("""
            SELECT id, food_id, amount_imperial as amount, unit_imperial as unit
            FROM recipes_ingredient
            WHERE recipe_id = %s
        """, [recipe_id]))
        context = {
            "recipe": recipe,
            "meal_types": MealType.choices,
            "recipe_types": RecipeType.choices,
            "foods" : Food.objects.raw(f"""
                SELECT id, name
                FROM recipes_food
            """),
            "units": Imperial.choices,
            "selected_ids": [i.food_id for i in ingreds],
            "existing": ingreds,
        }
    
    if request.method == "POST":
        name = request.POST.get("name", "").strip()
        meal_type = request.POST.get("meal_type", "")
        recipe_type = request.POST.get("recipe_type", "")
        cook_time = request.POST.get("cook_time", "")
        ingredients = [int(i) for i in request.POST.getlist("ingredients") if i.isdigit()]
        ingredients = set(ingredients)
        valid_ids = set()
        ingred_amount = {f: request.POST.get(f"amount_{f}", "") for f in ingredients}
        ingred_units = {f: request.POST.get(f"unit_{f}", "") for f in ingredients}
        if ingredients:
            ingred_marker =  "%s, " * len(ingredients)
            ingred_marker = ingred_marker[:-2]
            valid_ids = {i.id for i in Food.objects.raw(f"""
                SELECT id, name
                FROM recipes_food
                WHERE id IN ({ingred_marker})
            """, list(ingredients))} 
        if not name:
            context["error"] = "Enter a name for the recipe"
        elif not meal_type:
            context["error"] = "Enter a Meal Type"
        elif not recipe_type:
            context["error"] = "Enter a Recipe Type"
        elif not cook_time:
            context["error"] = "Enter a cook time"
        elif not cook_time.isdigit():
            context["error"] = "Enter a numerical cook time"
        elif int(cook_time) > 64800:
            context["error"] = "There is no way your recipe takes more than 45 days to cook"
        elif not ingredients:
            context["error"] = "Choose at least one ingredient"
        elif not ingredients <= valid_ids:
            context["error"] = "Invalid ingredient choice"
        elif not all(i.replace(".", "", 1).isdigit() and float(i) > 0 for i in ingred_amount.values()):
            context["error"] = "Enter a valid numerical entry"
        elif not all(float(i) < 99999 for i in ingred_amount.values()):
            context["error"] = "Input a smaller amount for one of your ingredients"
        elif not all(i in unit_list.values for i in ingred_units.values()):
            context["error"] = "Choose a valid unit"
        elif not recipe_type in RecipeType.values:
            context["error"] = "Choose a valid recipe type"
        elif len(name) > 255:
            context["error"] = "Choose a shorter recipe name"
        elif not meal_type in MealType.values:
            context["error"] = "Choose a valid meal type"
        else:
            with transaction.atomic():
                with connection.cursor() as cursor:
                    cursor.execute(
                        """
                        UPDATE recipes_recipe
                        SET name = %s, meal_type = %s, recipe_type = %s, cook_time = %s
                        WHERE id = %s AND creator_id = %s
                        """,
                        [name, meal_type, recipe_type, cook_time, recipe_id, request.user.id],
                    )
                    cursor.execute(
                        """
                        DELETE FROM recipes_ingredient
                        WHERE recipe_id = %s
                        """, [recipe_id]
                    )
                    rows = []
                    for i in ingredients:
                        amount = float(ingred_amount[i])
                        unit = ingred_units[i]
                        if unit == "batch" or unit == "piece":
                            amount_imperial = amount
                            amount_metric = amount
                            unit_imperial = unit
                            unit_metric = unit
                        elif unit == "stick":
                            amount_imperial = amount
                            amount_metric = amount * 113
                            unit_imperial = "stick"
                            unit_metric = "g"
                        elif isMetric:
                            amount_metric = amount
                            unit_metric = unit
                            unit_imperial = Unit_Converter[unit]
                            amount_imperial = round((amount * ureg(unit)).to(unit_imperial).magnitude)
                        else:
                            amount_imperial = amount
                            unit_imperial = unit
                            unit_metric = Unit_Converter[unit]
                            amount_metric = round((amount * ureg(unit)).to(unit_metric).magnitude)
                        rows.append((recipe_id, i, amount_imperial, amount_metric, unit_imperial, unit_metric))
                    cursor.executemany(
                        """
                        INSERT INTO recipes_ingredient (recipe_id, food_id, amount_imperial, amount_metric, unit_imperial, unit_metric)
                        VALUES (%s, %s, %s, %s, %s, %s)
                        """,
                        rows
                    )
            return(redirect("account"))
    return(render(request, "edit_recipe.html", context))