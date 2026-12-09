/**
 * @file sql_rows.cppm
 * @brief SQL type for mapping input fields to columns during sequence loading.
 */
module;

#include <bioseq/pg_compat.h>

#include <optional>
#include <type_traits>
#include <utility>

extern "C" {
#include "fmgr.h"
#include "utils/builtins.h"
}

export module bioseq.postgres.storage.io.sql_rows;

import bioseq.codegen.sql.annotation_model;
import bioseq.io.identifier_parser.formats;
import bioseq.postgres.support;

export namespace bioseq::storage::load_pg::composite_rows {

/** Header parser/generator formats, exposed as a native PostgreSQL enum.
 *
 * ```sql
 * -- List the supported header formats in their declared order.
 * SELECT unnest(enum_range(NULL::bioseq.header_format)) AS header_format;
 * ```
 */
using header_format [[bioseq_sql::type({
    .schema = bioseq::sql::fixed_schema<"bioseq">,
    .enum_labels = bioseq::io::identifier_parser::header_format_sql_names,
})]] = bioseq::io::identifier_parser::header_format;

/// A destination column and the input field used to fill it.

/**
 * ```sql
 * -- A column mapping stores the destination column first and the parsed FASTA header field second.
 * SELECT (mapping).column_name, (mapping).data_source
 * FROM (SELECT ROW('protein_id', 'accession')::bioseq.column_mapping AS mapping) AS sample;
 * ```
 */
struct [[bioseq_sql::type({
            .schema = bioseq::sql::fixed_schema<"bioseq">,
        })]] column_mapping {
    /// Destination column name as PostgreSQL text, or SQL NULL.
    std::optional<text*> column_name;
    /// Input header fild or expression  to read, stored as PostgreSQL text or SQL NULL.
    std::optional<text*> data_source;
};

static_assert(std::is_aggregate_v<column_mapping>);

/** FASTQ quality codec; NULL uses the declared destination or phred42.
 *
 * ```sql
 * -- Specify the FASTQ quality alphabet in a load options record.
 * SELECT (ROW('phred63', NULL)::bioseq.load_options).phred_type AS quality_alphabet;
 * ```
 */
struct [[bioseq_sql::type({.schema = bioseq::sql::fixed_schema<"bioseq">})]] load_options {
    /// @brief FASTQ quality alphabet. NULL uses the destination column's alphabet or phred42.
    std::optional<text*> phred_type;
    /// @brief Optional table used to look up reference sequences by identifier during import.
    [[bioseq_sql::column({.sql_type = bioseq::sql::pg::regclass})]]
    std::optional<Oid> reference_table;
};

/** Complete imported alignment facts, in original zero-based source coordinates.
 * CIGAR and sequence orientation describe stored values independently of FLAG.
 * Header context identifiers are local to the destination relation's IO metadata.
 *
 * ```sql
 * -- Read a mapping quality from an alignment record with the other fields unset.
 * SELECT a.mapq AS mapping_quality
 * FROM jsonb_populate_record(NULL::bioseq.alignment, '{"mapq":42}') AS a;
 * ```
 */
struct [[bioseq_sql::type({.schema = bioseq::sql::fixed_schema<"bioseq">})]] alignment {
    /// @brief SAM FLAG bit mask for the alignment record.
    std::optional<std::int32_t> flag;
    /// @brief Mapping quality reported for the alignment.
    std::optional<std::int32_t> mapq;
    /// @brief Name of the reference sequence.
    std::optional<text*> reference_name;
    /// @brief Length of the reference sequence in bases.
    std::optional<std::int64_t> reference_length;
    /// @brief Zero-based start of the aligned interval on the reference.
    std::optional<std::int64_t> target_start;
    /// @brief Exclusive end of the aligned interval on the reference.
    std::optional<std::int64_t> target_end;
    /// @brief Length of the query sequence in bases.
    std::optional<std::int64_t> query_length;
    /// @brief Zero-based start of the aligned interval on the original query.
    std::optional<std::int64_t> query_start;
    /// @brief Exclusive end of the aligned interval on the original query.
    std::optional<std::int64_t> query_end;
    /// @brief Reference on which the mate aligns.
    std::optional<text*> mate_reference;
    /// @brief Zero-based start of the mate alignment.
    std::optional<std::int64_t> mate_start;
    /// @brief Signed template length reported by the source record.
    std::optional<std::int64_t> template_length;
    /// @brief CIGAR sequence describing the alignment operations.
    [[bioseq_sql::column({.sql_type = bioseq::sql::custom_type<"bioseq.seq">})]]
    std::optional<Datum> cigar;
    /// @brief Auxiliary tags from the alignment record, encoded as JSON.
    [[bioseq_sql::column({.sql_type = bioseq::sql::pg::jsonb})]]
    std::optional<Datum> aux;
    /// @brief Orientation of the stored sequence relative to the original query or reference.
    std::optional<text*> source_orientation;
    /// @brief Whether the stored CIGAR describes the alignment core or the complete SAM CIGAR.
    std::optional<text*> cigar_form;
    /// @brief Identifier of the imported header in the destination relation's metadata.
    std::optional<std::int64_t> header_context_id;
    /// @brief Query template name from the source record.
    std::optional<text*> qname;
    /// @brief Numeric identifier of the query template, when available.
    std::optional<std::int64_t> template_id;
    /// @brief Numeric identifier of the query segment, when available.
    std::optional<std::int64_t> segment_id;
    /// @brief Numeric identifier of the reference sequence, when available.
    std::optional<std::int64_t> reference_id;
};

}  // namespace bioseq::storage::load_pg::composite_rows

export namespace bioseq::storage::load_pg {

/** Decode a native SQL enum Datum; a SQL NULL selects the caller's default. */
[[nodiscard]] inline bioseq::io::identifier_parser::header_format decode_header_format(
    std::optional<Datum> value,
    bioseq::io::identifier_parser::header_format null_default) {
    if (!value) return null_default;
    char* const label = bioseq::postgres::support::invoke_pg_as_cpp([value] {
        return DatumGetCString(DirectFunctionCall1(enum_out, *value));
    });
    auto parsed = bioseq::io::identifier_parser::parse_header_format_name(label);
    pfree(label);
    if (!parsed) {
        bioseq::postgres::support::raise_sql_error(
            ERRCODE_INVALID_PARAMETER_VALUE, {.message = std::move(parsed.error())});
    }
    return *parsed;
}

}  // namespace bioseq::storage::load_pg
