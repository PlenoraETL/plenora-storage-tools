//! Configuration, key and publication preconditions checked before mutation.

use super::{
    ErrorCategory, ErrorPhase, PROVIDER_ID, ProviderConnection, PublicationPolicy, PutRequest,
    RemoteEffect, RetryDisposition, SftpConnectionConfig, StorageError, StorageResult,
    configuration_error, validate_object_key,
};
use plenora_storage_core::is_remote_root;

/// Deserializes an admitted connection; the schema bounds are checked once by
/// `validate_config`, from `validate_connection`.
pub fn parse_config(connection: &ProviderConnection) -> StorageResult<SftpConnectionConfig> {
    serde_json::from_value(connection.config.clone()).map_err(|_| configuration_error())
}

/// Serde alone accepts values that `plenora-storage-sftp-connection-v1` rejects,
/// so the schema bounds are enforced here as well. Lengths are counted in code
/// points, as JSON Schema `maxLength` does.
pub fn validate_config(config: &SftpConnectionConfig) -> StorageResult<()> {
    let valid = (1..=253).contains(&config.host.chars().count())
        && !config.host.contains(char::is_whitespace)
        && !config.host.contains('\0')
        && config.port > 0
        && is_remote_root(&config.root)
        && config
            .host_key_sha256
            .as_ref()
            .is_none_or(|value| is_ssh_sha256_fingerprint(value));
    if valid {
        Ok(())
    } else {
        Err(configuration_error())
    }
}

/// Matches the `host_key_sha256` pattern of the SFTP connection contract. It is
/// checked even when unverified host keys are authorized, so that relaxing the
/// policy cannot also relax the configuration contract.
pub fn is_ssh_sha256_fingerprint(value: &str) -> bool {
    let Some(encoded) = value.strip_prefix("SHA256:") else {
        return false;
    };
    let body = encoded.strip_suffix('=').unwrap_or(encoded);
    body.len() == 43
        && body
            .bytes()
            .all(|byte| byte.is_ascii_alphanumeric() || matches!(byte, b'+' | b'/'))
}

/// A server-supplied name must be a public key, or the listing fails closed:
/// request keys arrive already admitted by the engine.
pub fn validate_key(key: &str) -> StorageResult<()> {
    validate_object_key(key).map_err(|error| error.with_provider(PROVIDER_ID))
}

pub fn validate_file_metadata(request: &PutRequest) -> StorageResult<()> {
    if request.content_type.is_some() || !request.metadata.is_empty() {
        return Err(StorageError::unsupported(
            "SFTP does not preserve object content type or custom metadata",
        )
        .with_provider(PROVIDER_ID));
    }
    Ok(())
}

pub fn validate_sftp_publication(
    connection: &ProviderConnection,
    overwrite: bool,
    publication_policy: PublicationPolicy,
) -> StorageResult<bool> {
    if publication_policy != PublicationPolicy::AtomicRequired {
        return Ok(false);
    }
    let config = parse_config(connection)?;
    if !config.atomic_rename || !overwrite {
        return Err(StorageError::new(
            ErrorCategory::Unsupported,
            ErrorPhase::Validate,
            RemoteEffect::None,
            RetryDisposition::Never,
            "SFTP_ATOMIC_PUBLICATION_UNAVAILABLE",
            "SFTP atomic publication requires a qualified atomic rename connection and overwrite=true",
        )
        .with_provider(PROVIDER_ID));
    }
    Ok(true)
}
