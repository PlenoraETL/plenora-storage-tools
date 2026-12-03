//! Provider-neutral public boundary for Plenora storage operations.

#![forbid(unsafe_code)]

#[cfg(not(any(target_os = "linux", target_os = "windows")))]
compile_error!("Plenora Storage supports only Linux and Windows");

mod capability;
mod control;
mod credentials;
mod engine;
mod error;
mod inactivity;
mod model;
mod network;
mod provider;
mod runtime;
mod runtime_admission;
mod timestamp;
mod unique_json;

pub use unique_json::validate_json;

pub use capability::{
    CAPABILITY_ATTRIBUTES_CONTRACT, CAPABILITY_NAME, CAPABILITY_SCHEMA_VERSION, COMPONENT_ID,
    CapabilityDocument, CapabilityInterface, CapabilityStatus, ExecutionControls,
    OperationCapability, PayloadCapability, ProviderCapabilities, SideEffect, Surface,
};
pub use control::{CancellationToken, ExecutionControl};
pub use credentials::{CredentialMaterial, CredentialResolver, EnvironmentCredentialResolver};
pub use engine::{
    DEFAULT_MAX_BUFFERED_PUT_BYTES, Engine, EngineConfig, LIST_CURSOR_MAX_ACTIVE,
    LIST_CURSOR_MAX_BYTES, LIST_CURSOR_TTL_SECONDS,
};
pub use error::{
    ErrorCategory, ErrorPhase, ExecutionId, RemoteEffect, RetryDisposition, StorageError,
    StorageResult,
};
pub use inactivity::{Inactivity, InactivityTimeout};
pub use model::{
    ArtifactMetadata, ArtifactReference, ArtifactSinkReference, CONNECTION_CONFIG_MAX_PROPERTIES,
    CopyInput, CopyRequest, DeleteInput, DeleteRequest, DeleteResult, GetInput, GetRequest,
    IntegrityMetadata, LIST_DEFAULT_MAX_ITEMS, ListInput, ListRequest, ListResult,
    OBJECT_KEY_MAX_CHARS, OPERATION_SCHEMA_VERSION, ObjectMetadata, ProviderConnection,
    ProviderListRequest, ProviderListResult, PublicationPolicy, PutInput, PutRequest, StatInput,
    StatRequest, TestInput, TestResult, TransferResult, admit_list_limit, directory_may_contain,
    is_remote_root, is_secret_field_name, key_matches_prefix, validate_object_key,
    validate_object_prefix, validate_operation_schema_version,
};
pub use network::resolve_network_target;
pub use provider::{OperationContext, StorageProvider};
pub use runtime::{
    ArtifactResolver, ArtifactRole, ArtifactSink, ArtifactSource, ERROR_CONTENT_TYPE,
    ERROR_CONTRACT, JSON_CONTENT_TYPE, RUNTIME_BINDING_VERSION, RUNTIME_OPERATIONS, RuntimeBinding,
    RuntimeInvocation, RuntimeOperationDescriptor, RuntimeRequestMetadata, RuntimeResultEnvelope,
    RuntimeResultMetadata, RuntimeRoute, SecretResolver,
};
pub use runtime_admission::validate_runtime_route;
pub use timestamp::rfc3339_from_system_time;
