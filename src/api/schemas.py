from drf_spectacular.extensions import OpenApiAuthenticationExtension
from drf_spectacular.openapi import AutoSchema
from drf_spectacular.utils import (
    OpenApiExample,
    OpenApiParameter,
    OpenApiResponse,
    OpenApiTypes,
)

from .authentication import API_KEY_HEADER
from .helpers import (
    EPISODE_SORTS,
    LIST_SORTS,
    MEDIA_STATUS_CHOICES,
    MEDIA_TYPE_COMPLETE_VALID_LIST,
    MEDIA_TYPE_VALID_LIST,
    SOURCES_COMPLETE_VALID_LIST,
    SOURCES_VALID_LIST,
    get_sorts,
)
from .serializers import ApiErrorResponseSerializer


class BearerAuthenticationScheme(OpenApiAuthenticationExtension):
    """Describe the custom bearer token auth scheme for OpenAPI generation."""

    target_class = "api.authentication.BearerAuthentication"
    name = "bearerAuth"

    def get_security_definition(self, _auto_schema):
        """Return the OpenAPI security scheme for bearer authentication."""
        return {
            "type": "http",
            "scheme": "bearer",
        }


class ApiKeyAuthenticationScheme(OpenApiAuthenticationExtension):
    """Describe the custom API key auth scheme for OpenAPI generation."""

    target_class = "api.authentication.APIKeyAuthentication"
    name = "ApiKeyAuth"

    def get_security_definition(self, _auto_schema):
        """Return the OpenAPI security scheme for header-based API keys."""
        return {
            "type": "apiKey",
            "in": "header",
            "name": API_KEY_HEADER,
        }


def _one_of_to_any_of(node):
    """Replace `oneOf` with `anyOf` in unions without a discriminator."""
    if isinstance(node, list):
        for child in node:
            _one_of_to_any_of(child)
    elif isinstance(node, dict):
        if "oneOf" in node and "discriminator" not in node:
            node["anyOf"] = node.pop("oneOf")
        for child in node.values():
            _one_of_to_any_of(child)


def polymorphic_any_of_hook(result, generator, request, public):  # noqa: ARG001
    """Postprocessing hook for polymorphic serializers without a discriminator."""
    _one_of_to_any_of(result)
    return result


BadRequestResponse = OpenApiResponse(
    ApiErrorResponseSerializer,
    description="Bad request",
    examples=[
        OpenApiExample(
            "Invalid request example",
            description="Invalid request example",
            summary="Invalid request example",
            value={"detail": "Invalid request."},
        )
    ],
)

ForbiddenResponse = OpenApiResponse(
    ApiErrorResponseSerializer,
    description="Forbidden",
    examples=[
        OpenApiExample(
            "No permission example",
            description="No permission example",
            summary="No permission example",
            value={"detail": "Forbidden"},
        ),
    ],
)

UnauthorizedResponse = OpenApiResponse(
    ApiErrorResponseSerializer,
    description="Unauthorized",
    examples=[
        OpenApiExample(
            "No authentication example",
            description="No authentication example",
            summary="No authentication example",
            value={"detail": "Authentication credentials were not provided."},
        ),
        OpenApiExample(
            "Invalid token example",
            description="Invalid token example",
            summary="Invalid token example",
            value={"detail": "Invalid token"},
        ),
    ],
)

ConflictResponse = OpenApiResponse(
    ApiErrorResponseSerializer,
    description="Conflict",
    examples=[
        OpenApiExample(
            "Already tracked example",
            description="Already tracked example",
            summary="Already tracked example",
            value={"detail": "Conflict. Breaking Bad is already tracked."},
        )
    ],
)

BadGatewayResponse = OpenApiResponse(
    ApiErrorResponseSerializer,
    description="The metadata provider failed",
    examples=[
        OpenApiExample(
            "Provider error example",
            description="Provider error example",
            summary="Provider error example",
            value={
                "detail": (
                    "There was an error contacting the MyAnimeList API (HTTP 503). "
                    "Check the logs for more details."
                )
            },
        )
    ],
)

InternalServerErrorResponse = OpenApiResponse(
    ApiErrorResponseSerializer,
    description="Internal server error",
    examples=[
        OpenApiExample(
            "Internal server error example",
            description="Internal server error",
            summary="Internal server error",
            value={"detail": "Internal server error."},
        )
    ],
)

NotFoundResponse = OpenApiResponse(
    ApiErrorResponseSerializer,
    description="Not found",
    examples=[
        OpenApiExample(
            "Not found example",
            description="Not found example",
            summary="Not found example",
            value={"detail": "Not found."},
        )
    ],
)

TooManyRequestsResponse = OpenApiResponse(
    ApiErrorResponseSerializer,
    description="Too Many Requests",
    examples=[
        OpenApiExample(
            "Sync too soon example",
            description="Sync too soon example",
            summary="Sync too soon example",
            value={
                "detail": ("The data was recently synced, please wait a few seconds.")
            },
        )
    ],
)

PaginationLimitParam = OpenApiParameter(
    name="limit",
    type={"type": "integer", "minimum": 1, "default": 20},
    location=OpenApiParameter.QUERY,
    description="Maximum number of results to return (default: 20).",
)

PaginationOffsetParam = OpenApiParameter(
    name="offset",
    type={"type": "integer", "minimum": 0, "default": 0},
    location=OpenApiParameter.QUERY,
    description="Number of results to skip before returning items (default: 0).",
)

ListSortParam = OpenApiParameter(
    name="sort",
    type=OpenApiTypes.STR,
    location=OpenApiParameter.QUERY,
    description=(
        "Sort order for results, by name when it's missing. Lists with the same "
        "value are sorted by name, and lists without items come last when sorted "
        "by update."
    ),
    enum=[
        suffix_sort
        for sort in LIST_SORTS
        for suffix_sort in (f"{sort}_asc", f"{sort}_desc")
    ],
)

MediaSortParam = OpenApiParameter(
    name="sort",
    type=OpenApiTypes.STR,
    location=OpenApiParameter.QUERY,
    description=(
        "Sort field, optionally followed by `_asc` or `_desc` "
        "(default: ascending). Episodes only support a subset of the sorts: "
        f"{', '.join(EPISODE_SORTS)}."
    ),
    enum=[
        suffix_sort
        for sort in get_sorts()
        for suffix_sort in (sort, f"{sort}_asc", f"{sort}_desc")
    ],
)

ListSearchParam = OpenApiParameter(
    name="search",
    type=OpenApiTypes.STR,
    location=OpenApiParameter.QUERY,
    description="Case-insensitive substring search on list name or description.",
)


def _path_param(name, description, *, param_type=OpenApiTypes.STR, enum=None):
    """Build a required path parameter."""
    return OpenApiParameter(
        name=name,
        type=param_type,
        location=OpenApiParameter.PATH,
        description=description,
        required=True,
        enum=enum,
    )


MediaTypeParam = _path_param(
    "media_type",
    "Type of media item.",
    enum=MEDIA_TYPE_VALID_LIST,
)

MediaTypeCompleteParam = _path_param(
    "media_type",
    "Type of media item.",
    enum=MEDIA_TYPE_COMPLETE_VALID_LIST,
)

MediaTypeCompleteQueryParam = OpenApiParameter(
    name="media_type",
    type=OpenApiTypes.STR,
    location=OpenApiParameter.QUERY,
    description="Type of media item.",
    required=False,
    enum=MEDIA_TYPE_COMPLETE_VALID_LIST,
)

MediaIdParam = _path_param("media_id", "ID of the media item.")

UsernameParam = _path_param("username", "Username of the user.")

SourceCompleteParam = _path_param(
    "source",
    "Source of the media item data.",
    enum=SOURCES_COMPLETE_VALID_LIST,
)

SeasonNumberParam = _path_param(
    "season_number",
    "Season number for the specified media item.",
    param_type=OpenApiTypes.INT,
)

EpisodeNumberParam = _path_param(
    "episode_number",
    "Episode number for the specified media item.",
    param_type=OpenApiTypes.INT,
)

ListIdParam = _path_param("list_id", "The ID of the list.", param_type=OpenApiTypes.INT)

# Path parameters of the media, season and episode routes
MEDIA_PATH_PARAMS = [MediaTypeParam, SourceCompleteParam, MediaIdParam]
SEASON_PATH_PARAMS = [*MEDIA_PATH_PARAMS, SeasonNumberParam]
EPISODE_PATH_PARAMS = [*SEASON_PATH_PARAMS, EpisodeNumberParam]

PAGINATION_PARAMS = [PaginationLimitParam, PaginationOffsetParam]


def consumption_id_param(action):
    """Build the consumption entry path parameter of an action (e.g. `delete`)."""
    return _path_param(
        "consumption_id",
        f"The ID of the consumption entry to {action}",
        param_type=OpenApiTypes.INT,
    )


def history_id_param(action):
    """Build the changes history record path parameter of an action."""
    return _path_param(
        "history_id",
        f"The ID of the changes history record to {action}.",
    )


def list_path_param(name, description):
    """Build an integer path parameter of the list routes."""
    return _path_param(name, description, param_type=OpenApiTypes.INT)


MediaStatusFilterParam = OpenApiParameter(
    name="status",
    type=OpenApiTypes.INT,
    location=OpenApiParameter.QUERY,
    required=False,
    description=(
        "Filter by tracking status, with the integer values of the `status` "
        "field: "
        + ", ".join(f"`{value}` {label}" for value, label in MEDIA_STATUS_CHOICES)
        + ". Omit it to return all the statuses."
    ),
    enum=[value for value, _label in MEDIA_STATUS_CHOICES],
)

MediaSearchParam = OpenApiParameter(
    name="search",
    type=OpenApiTypes.STR,
    location=OpenApiParameter.QUERY,
    required=False,
    description="Search query to filter media by title, case insensitive.",
)

ListItemsSearchParam = OpenApiParameter(
    name="search",
    type=OpenApiTypes.STR,
    location=OpenApiParameter.QUERY,
    required=False,
    description="Search query to filter list items by title.",
)


class ApiAutoSchema(AutoSchema):
    """Add the error responses shared by all the endpoints.

    Every endpoint can fail with a 500, and the ones that require
    authentication with a 401, so the views only declare the other responses.
    """

    def _get_response_bodies(self, direction="response"):
        """Return the declared responses with the shared error responses."""
        responses = super()._get_response_bodies(direction)

        shared = {"500": InternalServerErrorResponse}
        if self.view.permission_classes:
            shared["401"] = UnauthorizedResponse
        for code, response in shared.items():
            if code not in responses:
                responses[code] = self._get_response_for_code(
                    response,
                    code,
                    direction=direction,
                )
        return dict(sorted(responses.items()))


UsernameParam = _path_param("username", "Username of the user.")

SourceParam = _path_param(
    "source",
    "Source of the media item data.",
    enum=SOURCES_VALID_LIST,
)

WatchProviderRegionParam = OpenApiParameter(
    name="region",
    type=OpenApiTypes.STR,
    location=OpenApiParameter.QUERY,
    description=(
        "ISO 3166-1 country code to get watch providers for "
        "(default: user's watch provider region)."
    ),
    required=False,
)

PersonIdParam = _path_param("person_id", "ID of the person.")

PersonSourceParam = _path_param(
    "source",
    "Source of person data.",
    enum=["tmdb"],
)

KnownForMediaTypeParam = OpenApiParameter(
    name="media_type",
    type=OpenApiTypes.STR,
    location=OpenApiParameter.QUERY,
    description="Only return media of this type (default: all).",
    required=False,
    enum=["movie", "tv"],
)

CrewDepartmentParam = OpenApiParameter(
    name="department",
    type=OpenApiTypes.STR,
    location=OpenApiParameter.QUERY,
    description=(
        "Only return crew of this department, case-insensitive "
        "(e.g. Directing, Writing, Production, Sound, Camera). "
        "Anime staff have no department."
    ),
    required=False,
)

KnownForDepartmentParam = OpenApiParameter(
    name="department",
    type=OpenApiTypes.STR,
    location=OpenApiParameter.QUERY,
    description=(
        "Only return credits of this department, case-insensitive "
        "(e.g. Acting, Directing, Writing, Production) (default: all)."
    ),
    required=False,
)

MediaImageTypeParam = OpenApiParameter(
    name="type",
    type=OpenApiTypes.STR,
    location=OpenApiParameter.QUERY,
    description=(
        "Only return images of this type, others are empty (default: all). "
        "Backdrops are only available for movies, tv series and games, "
        "screenshots only for games and logos only for movies and tv series."
    ),
    required=False,
    enum=["posters", "backdrops", "screenshots", "logos"],
)

CompanyRoleParam = OpenApiParameter(
    name="role",
    type=OpenApiTypes.STR,
    location=OpenApiParameter.QUERY,
    description="Only return companies with this role (default: all).",
    required=False,
    enum=["developer", "publisher", "porting", "supporting"],
)

VoiceActorLanguageParam = OpenApiParameter(
    name="language",
    type=OpenApiTypes.STR,
    location=OpenApiParameter.QUERY,
    description=(
        "Language of the voice actors, only for anime (default: japanese). "
        "Characters without a voice actor in that language are left out."
    ),
    required=False,
    enum=[
        "japanese",
        "english",
        "korean",
        "italian",
        "spanish",
        "portuguese",
        "french",
        "german",
        "hebrew",
        "hungarian",
    ],
)
