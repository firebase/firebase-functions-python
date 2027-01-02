# Copyright 2022 Google Inc.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
"""
Options unit tests.
"""

import pytest
import yaml
from pytest import raises

from firebase_functions import alerts_fn, https_fn, options, params, pubsub_fn
from firebase_functions.alerts import (
    app_distribution_fn,
    billing_fn,
    crashlytics_fn,
    performance_fn,
)
from firebase_functions.private.serving import functions_as_yaml, merge_required_apis

# pylint: disable=protected-access

ALERT_SECRET = params.SecretParam("GITLAB_PERSONAL_ACCESS_TOKEN")


@https_fn.on_call()
def asamplefunction(_):
    return "hello world"


@https_fn.on_call(preserve_external_changes=True)
def asamplefunctionpreserved(_):
    return "hello world"


@pytest.fixture(autouse=True)
def _cleanup_global_options():
    """Reset global options so each test runs with a clean state."""
    original_options = options._GLOBAL_OPTIONS
    options._GLOBAL_OPTIONS = options.RuntimeOptions()
    yield
    options._GLOBAL_OPTIONS = original_options


def test_set_global_options():
    """
    Testing if setting a global option internally change the values.
    """
    assert options._GLOBAL_OPTIONS.max_instances is None, "option should not already be set"
    options.set_global_options(max_instances=2)
    assert options._GLOBAL_OPTIONS.max_instances == 2, "option was not set"


def test_global_options_merged_with_provider_options():
    """
    Testing a global option is used when no provider option is set.
    """
    options.set_global_options(max_instances=66)
    pubsub_options = options.PubSubOptions(topic="foo")  # pylint: disable=unexpected-keyword-arg
    pubsub_options_dict = pubsub_options._asdict_with_global_options()
    assert pubsub_options_dict["topic"] == "foo", "'topic' property missing from dict"
    assert "options" not in pubsub_options_dict, "'options' key should not exist in dict"
    assert pubsub_options_dict["max_instances"] == 66, (
        "provider option did not update using the global option"
    )


def _endpoint_cpu(**fn_options):
    @https_fn.on_request(**fn_options)
    def fn(_):
        return "hello world"

    return fn.__firebase_endpoint__.cpu


def test_set_global_options_without_cpu_leaves_cpu_unset():
    options.set_global_options(region="europe-west1")

    assert options._GLOBAL_OPTIONS.cpu is None, "global cpu should not be set"
    assert "cpu" not in options.HttpsOptions()._asdict_with_global_options()
    assert _endpoint_cpu() is None, "endpoint cpu should not be set"


def test_set_global_options_without_cpu_omits_cpu_from_yaml():
    options.set_global_options(region="europe-west1")

    @https_fn.on_request()
    def fn(_):
        return "hello world"

    assert "cpu" not in functions_as_yaml({"fn": fn})


def test_set_global_options_explicit_gcf_gen1_cpu_is_kept():
    options.set_global_options(cpu="gcf_gen1")

    assert _endpoint_cpu() == "gcf_gen1"


def test_set_global_options_numeric_cpu_is_kept():
    options.set_global_options(cpu=2)

    assert _endpoint_cpu() == 2


def test_function_cpu_overrides_global_cpu():
    options.set_global_options(cpu=2)

    assert _endpoint_cpu(cpu=4) == 4
    assert _endpoint_cpu(cpu="gcf_gen1") == "gcf_gen1"


def test_set_global_options_reset_value_cpu_is_kept():
    options.set_global_options(cpu=options.RESET_VALUE)

    @https_fn.on_request()
    def fn(_):
        return "hello world"

    assert fn.__firebase_endpoint__.cpu == options.RESET_VALUE
    assert "    cpu: null\n" in functions_as_yaml({"fn": fn})


def test_cpu_unset_without_global_options():
    assert _endpoint_cpu() is None


@pytest.mark.parametrize(
    "vpc_connector_expr_factory",
    [
        lambda: params.StringParam("VPC_CONNECTOR"),
        lambda: params.BoolParam("USE_VPC").equals(True).then("my-vpc", ""),
    ],
)
def test_set_global_options_accepts_vpc_connector_expression(vpc_connector_expr_factory):
    vpc_connector_expr = vpc_connector_expr_factory()
    options.set_global_options(vpc_connector=vpc_connector_expr)

    assert options._GLOBAL_OPTIONS.vpc_connector == vpc_connector_expr, (
        "global vpc_connector expression was not stored"
    )

    https_options = options.HttpsOptions()
    endpoint = https_options._endpoint(func_name="test_vpc_global")

    assert endpoint.vpc is not None, "vpc block was not set on endpoint"
    assert endpoint.vpc["connector"] == str(vpc_connector_expr), (
        "global vpc_connector Expression[str] was not applied to the endpoint"
    )


def test_https_options_removes_cors():
    """
    Testing _HttpsOptions strips out the 'cors' property when converted to a dict.
    """
    https_options = options.HttpsOptions(cors=options.CorsOptions(cors_origins="*"))
    assert https_options.cors.cors_origins == "*", "cors options were not set"
    https_options_dict = https_options._asdict_with_global_options()
    assert "cors" not in https_options_dict, "'cors' key should not exist in dict"


def test_options_asdict_uses_cel_representation():
    """
    Test Param or Expression option values are converted to their
    CEL values for manifest representation.
    """
    int_param = params.IntParam("MIN")
    https_options_dict = options.HttpsOptions(min_instances=int_param)._asdict_with_global_options()
    assert https_options_dict["min_instances"] == f"{int_param}", (
        "param was not converted to CEL string"
    )


def test_options_preserve_external_changes():
    """
    Testing if setting a global option internally change the values.
    """
    assert options._GLOBAL_OPTIONS.preserve_external_changes is None, (
        "option should not already be set"
    )
    options.set_global_options(
        preserve_external_changes=False,
        min_instances=5,
    )
    options_asdict = options._GLOBAL_OPTIONS._asdict_with_global_options()
    assert options_asdict["max_instances"] is options.RESET_VALUE, "option should be RESET_VALUE"
    assert options_asdict["min_instances"] == 5, "option should be set"

    firebase_functions = {
        "asamplefunction": asamplefunction,
    }
    yaml = functions_as_yaml(firebase_functions)
    # A quick check to make sure the yaml has null values
    # where we expect.
    assert "    availableMemoryMb: null\n" in yaml, "availableMemoryMb not in yaml"
    assert "    serviceAccountEmail: null\n" in yaml, "serviceAccountEmail not in yaml"

    firebase_functions2 = {
        "asamplefunctionpreserved": asamplefunctionpreserved,
    }
    yaml = functions_as_yaml(firebase_functions2)
    assert "    availableMemoryMb: null\n" not in yaml, "availableMemoryMb found in yaml"
    assert "    serviceAccountEmail: null\n" not in yaml, "serviceAccountEmail found in yaml"


def test_merge_apis_empty_input():
    """
    This test checks the behavior of the merge_required_apis function
    when the input is an empty list. The desired outcome for this test
    is to receive an empty list as output. This test ensures that the
    function can handle the situation where there are no input APIs to merge.
    """
    required_apis = []
    expected_output = []
    merged_apis = merge_required_apis(required_apis)

    assert merged_apis == expected_output, f"Expected {expected_output}, but got {merged_apis}"


def test_merge_apis_no_duplicate_apis():
    """
    This test verifies that the merge_required_apis function functions
    correctly when the input is a list of unique APIs with no duplicates.
    The expected result is a list containing the same unique APIs in the
    input list. This test confirms that the function processes and returns
    APIs without modification when there is no duplication.
    """
    required_apis = [
        {"api": "API1", "reason": "Reason 1"},
        {"api": "API2", "reason": "Reason 2"},
        {"api": "API3", "reason": "Reason 3"},
    ]

    expected_output = [
        {"api": "API1", "reason": "Reason 1"},
        {"api": "API2", "reason": "Reason 2"},
        {"api": "API3", "reason": "Reason 3"},
    ]

    merged_apis = merge_required_apis(required_apis)

    assert merged_apis == expected_output, f"Expected {expected_output}, but got {merged_apis}"


def test_merge_apis_duplicate_apis():
    """
    This test evaluates the merge_required_apis function when the
    input list contains duplicate APIs with different reasons.
    The desired outcome for this test is a list where the duplicate
    APIs are merged properly and reasons are combined.
    This test ensures that the function correctly merges the duplicate
    APIs and combines the reasons associated with them.
    """
    required_apis = [
        {"api": "API1", "reason": "Reason 1"},
        {"api": "API2", "reason": "Reason 2"},
        {"api": "API1", "reason": "Reason 3"},
        {"api": "API2", "reason": "Reason 4"},
    ]

    expected_output = [
        {"api": "API1", "reason": "Reason 1 Reason 3"},
        {"api": "API2", "reason": "Reason 2 Reason 4"},
    ]

    merged_apis = merge_required_apis(required_apis)

    assert len(merged_apis) == len(expected_output), (
        f"Expected a list of length {len(expected_output)}, but got {len(merged_apis)}"
    )

    for expected_item in expected_output:
        assert expected_item in merged_apis, (
            f"Expected item {expected_item} missing from the merged list"
        )

    for actual_item in merged_apis:
        assert actual_item in expected_output, (
            f"Unexpected item {actual_item} found in the merged list"
        )


def test_invoker_with_one_element_doesnt_throw():
    options.HttpsOptions(invoker=["public"])._endpoint(func_name="test")


def test_invoker_with_no_element_throws():
    with raises(
        AssertionError, match="HttpsOptions: Invalid option for invoker - must be a non-empty list."
    ):
        options.HttpsOptions(invoker=[])._endpoint(func_name="test")


@pytest.mark.parametrize(
    "vpc_connector_expr_factory",
    [
        lambda: params.StringParam("VPC_CONNECTOR"),
        lambda: params.BoolParam("USE_VPC").equals(True).then("my-vpc", ""),
    ],
)
def test_vpc_connector_accepts_expression(vpc_connector_expr_factory):
    vpc_connector_expr = vpc_connector_expr_factory()
    https_options = options.HttpsOptions(vpc_connector=vpc_connector_expr)
    https_options_dict = https_options._asdict_with_global_options()

    # The options dict should contain the CEL string representation for the expression.
    assert https_options_dict["vpc_connector"] == str(vpc_connector_expr), (
        "vpc_connector expression was not converted to CEL string"
    )

    # The generated endpoint should map the resolved vpc_connector into the vpc block.
    endpoint = https_options._endpoint(func_name="test_vpc")
    assert endpoint.vpc is not None, "vpc block was not set on endpoint"
    assert endpoint.vpc["connector"] == str(vpc_connector_expr), (
        "vpc connector was not set from vpc_connector Expression[str]"
    )


def test_vpc_connector_expression_with_egress_settings():
    vpc_connector_expr = params.StringParam("VPC_CONNECTOR")
    https_options = options.HttpsOptions(
        vpc_connector=vpc_connector_expr,
        vpc_connector_egress_settings=options.VpcEgressSetting.ALL_TRAFFIC,
    )

    endpoint = https_options._endpoint(func_name="test_vpc_egress")
    assert endpoint.vpc is not None, "vpc block was not set on endpoint"
    assert endpoint.vpc["connector"] == str(vpc_connector_expr), (
        "vpc connector was not set from vpc_connector Expression[str]"
    )
    assert endpoint.vpc.get("egressSettings") == options.VpcEgressSetting.ALL_TRAFFIC.value, (
        "egressSettings was not set alongside an Expression[str] vpc_connector"
    )


def _assert_alert_endpoint_options(endpoint, expected_alert_type, expect_app_id: str | None = None):
    assert endpoint.region == ["europe-west1"]
    assert endpoint.maxInstances == 1
    assert endpoint.secretEnvironmentVariables == [{"key": "GITLAB_PERSONAL_ACCESS_TOKEN"}]
    assert endpoint.eventTrigger["retry"] is True
    assert endpoint.eventTrigger["eventFilters"]["alerttype"] == expected_alert_type
    if expect_app_id is None:
        assert "appid" not in endpoint.eventTrigger["eventFilters"]
    else:
        assert endpoint.eventTrigger["eventFilters"]["appid"] == expect_app_id


def test_crashlytics_options_preserved_in_alert_endpoint():
    @crashlytics_fn.on_new_fatal_issue_published(
        secrets=[ALERT_SECRET],
        region="europe-west1",
        max_instances=1,
        retry=True,
        app_id="app-123",
    )
    def sample(_event):
        return None

    _assert_alert_endpoint_options(
        sample.__firebase_endpoint__,
        "crashlytics.newFatalIssue",
        expect_app_id="app-123",
    )


def test_app_distribution_options_preserved_in_alert_endpoint():
    @app_distribution_fn.on_new_tester_ios_device_published(
        secrets=[ALERT_SECRET],
        region="europe-west1",
        max_instances=1,
        retry=True,
        app_id="app-123",
    )
    def sample(_event):
        return None

    _assert_alert_endpoint_options(
        sample.__firebase_endpoint__,
        "appDistribution.newTesterIosDevice",
        expect_app_id="app-123",
    )


def test_performance_options_preserved_in_alert_endpoint():
    @performance_fn.on_threshold_alert_published(
        secrets=[ALERT_SECRET],
        region="europe-west1",
        max_instances=1,
        retry=True,
        app_id="app-123",
    )
    def sample(_event):
        return None

    _assert_alert_endpoint_options(
        sample.__firebase_endpoint__,
        "performance.threshold",
        expect_app_id="app-123",
    )


def test_billing_options_preserved_in_alert_endpoint():
    @billing_fn.on_plan_update_published(
        secrets=[ALERT_SECRET],
        region="europe-west1",
        max_instances=1,
        retry=True,
    )
    def sample(_event):
        return None

    _assert_alert_endpoint_options(
        sample.__firebase_endpoint__,
        "billing.planUpdate",
    )


def test_firebase_alert_options_preserved_in_alert_endpoint():
    @alerts_fn.on_alert_published(
        alert_type=alerts_fn.AlertType.CRASHLYTICS_NEW_FATAL_ISSUE,
        secrets=[ALERT_SECRET],
        region="europe-west1",
        max_instances=1,
        retry=True,
        app_id="app-123",
    )
    def sample(_event):
        return None

    _assert_alert_endpoint_options(
        sample.__firebase_endpoint__,
        "crashlytics.newFatalIssue",
        expect_app_id="app-123",
    )


def test_auth_options_preserved_in_endpoint():
    from firebase_functions import identity_fn

    @identity_fn.on_user_created(
        secrets=[ALERT_SECRET],
        region="europe-west1",
        max_instances=1,
        retry=True,
        tenant_id="tenant-123",
    )
    def sample(_event):
        return None

    endpoint = sample.__firebase_endpoint__
    assert endpoint.region == ["europe-west1"]
    assert endpoint.maxInstances == 1
    assert endpoint.secretEnvironmentVariables == [{"key": "GITLAB_PERSONAL_ACCESS_TOKEN"}]
    assert endpoint.eventTrigger["retry"] is True
    assert endpoint.eventTrigger["region"] == "global"
    assert endpoint.eventTrigger["eventType"] == "google.firebase.auth.user.v2.created"
    assert endpoint.eventTrigger["eventFilters"]["tenantid"] == "tenant-123"


def test_global_secret_param_bindings_use_secret_names():
    global_secret = params.SecretParam("GLOBAL_OPTIONS_SECRET_TEST")
    local_secret = params.SecretParam("LOCAL_OPTIONS_SECRET_TEST")
    options.set_global_options(secrets=[global_secret])

    @https_fn.on_request()
    def inherited_http(_):
        return "OK"

    @pubsub_fn.on_message_published(topic="test-topic")
    def inherited_event(_):
        return None

    @https_fn.on_request(secrets=[local_secret])
    def local_override(_):
        return "OK"

    @https_fn.on_request(secrets=[])
    def clear_secrets(_):
        return "OK"

    options.set_global_options(secrets=["GLOBAL_OPTIONS_LITERAL_TEST"])

    @https_fn.on_request()
    def inherited_literal(_):
        return "OK"

    manifest = yaml.safe_load(
        functions_as_yaml(
            {
                func.__name__: func
                for func in (
                    inherited_http,
                    inherited_event,
                    local_override,
                    clear_secrets,
                    inherited_literal,
                )
            }
        )
    )
    endpoints = manifest["endpoints"]
    assert endpoints["inherited_http"]["secretEnvironmentVariables"] == [
        {"key": "GLOBAL_OPTIONS_SECRET_TEST"}
    ]
    assert endpoints["inherited_event"]["secretEnvironmentVariables"] == [
        {"key": "GLOBAL_OPTIONS_SECRET_TEST"}
    ]
    assert endpoints["local_override"]["secretEnvironmentVariables"] == [
        {"key": "LOCAL_OPTIONS_SECRET_TEST"}
    ]
    assert endpoints["clear_secrets"]["secretEnvironmentVariables"] == []
    assert endpoints["inherited_literal"]["secretEnvironmentVariables"] == [
        {"key": "GLOBAL_OPTIONS_LITERAL_TEST"}
    ]


def test_secret_reset_value_does_not_inherit_global_bindings():
    options.set_global_options(secrets=["GLOBAL_SECRET_RESET_TEST"])

    @https_fn.on_request(secrets=options.RESET_VALUE)
    def cleared(_):
        return "OK"

    manifest = yaml.safe_load(functions_as_yaml({"cleared": cleared}))
    assert manifest["endpoints"]["cleared"]["secretEnvironmentVariables"] == []


@pytest.mark.parametrize("as_iterable", [tuple, iter])
def test_existing_local_iterable_secret_bindings_keep_precedence(as_iterable):
    local_secret = params.SecretParam(f"LOCAL_ITERABLE_SECRET_{as_iterable.__name__.upper()}")
    options.set_global_options(secrets=["GLOBAL_ITERABLE_SECRET_TEST"])

    @https_fn.on_request(secrets=as_iterable([local_secret, "LOCAL_LITERAL_SECRET_TEST"]))
    def overridden(_):
        return "OK"

    manifest = yaml.safe_load(functions_as_yaml({"overridden": overridden}))
    assert manifest["endpoints"]["overridden"]["secretEnvironmentVariables"] == [
        {"key": local_secret.name},
        {"key": "LOCAL_LITERAL_SECRET_TEST"},
    ]
