from src.infrastructure.deploy.contracts import (
    ImageBuildContract,
    image_runs_as_non_root,
    secret_not_baked_in_image,
    uv_lock_is_frozen,
)


def test_image_runs_as_non_root():
    assert image_runs_as_non_root(
        ImageBuildContract(
            runtime_user="app",
            uv_lock_frozen=True,
            baked_environment={},
            runtime_secret_refs=frozenset(),
        )
    )
    assert not image_runs_as_non_root(
        ImageBuildContract(
            runtime_user="root",
            uv_lock_frozen=True,
            baked_environment={},
            runtime_secret_refs=frozenset(),
        )
    )


def test_uv_lock_is_frozen():
    assert uv_lock_is_frozen(
        ImageBuildContract(
            runtime_user="app",
            uv_lock_frozen=True,
            baked_environment={},
            runtime_secret_refs=frozenset(),
        )
    )


def test_secret_not_baked_in_image():
    contract = ImageBuildContract(
        runtime_user="app",
        uv_lock_frozen=True,
        baked_environment={"APP_ENV": "prod"},
        runtime_secret_refs=frozenset({"SUPABASE_SERVICE_ROLE_KEY", "DISCORD_WEBHOOK_SECRET"}),
    )

    assert secret_not_baked_in_image(
        contract,
        ["SUPABASE_SERVICE_ROLE_KEY", "DISCORD_WEBHOOK_SECRET"],
    )

    leaky = ImageBuildContract(
        runtime_user="app",
        uv_lock_frozen=True,
        baked_environment={"SUPABASE_SERVICE_ROLE_KEY": "do-not-bake"},
        runtime_secret_refs=frozenset({"SUPABASE_SERVICE_ROLE_KEY"}),
    )
    assert not secret_not_baked_in_image(leaky, ["SUPABASE_SERVICE_ROLE_KEY"])
