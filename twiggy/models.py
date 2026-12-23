from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator

Diet = Literal["veg", "jain", "eggetarian", "nonveg"]
City = Literal["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"]
Allergen = Literal["peanut", "tree_nut", "soy", "egg", "dairy", "gluten", "shellfish"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Profile(Strict):
    diet: Diet
    city: City
    allergens: list[Allergen] = Field(default_factory=list)
    budget: int = Field(500, gt=0, le=1000000)
    address: str = Field("", max_length=400)
    lat: float | None = Field(None, ge=-90, le=90)
    lng: float | None = Field(None, ge=-180, le=180)

    @model_validator(mode="after")
    def coordinates(self):
        if (self.lat is None) != (self.lng is None):
            raise ValueError("Supply both coordinates")
        return self


class Filters(Strict):
    cuisine: str = ""
    veg: bool = False
    max_price: int | None = Field(None, gt=0)
    min_rating: float = Field(0, ge=0, le=5)
    max_eta: int | None = Field(None, gt=0)
    min_spice: int = Field(1, ge=1, le=5)
    exclude: list[Allergen] = Field(default_factory=list)
    dish: str = ""
    jain: bool = False
    max_spice: int = Field(5, ge=1, le=5)
    restaurant: str = ""
    restaurant_id: str = ""
    omit_id: str = ""


class Listing(BaseModel):
    id: str
    name: str
    city: City
    cuisine: str
    rating: float
    min_price: int
    eta_minutes: int


class Item(BaseModel):
    id: str
    restaurant_id: str
    name: str
    veg_type: Literal["veg", "egg", "nonveg"]
    jain_friendly: bool
    spice_level: int
    allergens: list[Allergen]
    price: int
    prep_minutes: int
    rating: float
    eta_minutes: int


class Pick(Item):
    restaurant: str
    reason: str
    past_orders: int


class Results(BaseModel):
    restaurants: list[Listing]
    recommendations: list[Pick] = Field(default_factory=list)


class Menu(BaseModel):
    dishes: list[Item]


class Edit(Strict):
    dish_id: str
    quantity: int = Field(1, ge=0, le=100)
    operation: Literal["add", "set", "remove", "swap"] = "add"
    replace_id: str | None = None
    expected_quantity: int | None = Field(None, ge=1, le=100)
    expected_price: int | None = Field(None, gt=0)
    max_total: int | None = Field(None, gt=0)
    conditions: Filters | None = None


class Line(Item):
    quantity: int


class Cart(BaseModel):
    items: list[Line]
    total: int
    eta_minutes: int


class Preview(Cart):
    confirmation_id: str
    expires_at: int
    requires_second_confirmation: bool


class Checkout(Strict):
    confirmation_id: str
    second_confirmation: bool = False


class Receipt(Cart):
    order_id: str
    status: Literal["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED", "CANCELLED"]
