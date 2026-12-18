package com.banking.ledger.repository;

import java.time.Instant;
import java.util.List;
import org.springframework.data.jpa.repository.EntityGraph;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

/**
 * Spring Data JPA contract for the Account -> LedgerEntry -> Counterparty graph.
 *
 * A unit test seeded with 5 accounts passes both findActiveAccountsLazy and
 * findActiveAccountsWithGraph in under 15 ms. At 2,000 active accounts, the
 * LAZY path emits 1 + 2,000 + 2,000 (or 1 + N) round-trips depending on
 * child traversal depth, while the JOIN FETCH path executes 1 SQL statement.
 */
public interface AccountRepository extends JpaRepository<AccountEntity, Long> {

    /**
     * Anti-pattern: loads Account rows only. Iterating account.getLedgerEntries()
     * and entry.getCounterparty() inside a service loop triggers Hibernate LAZY
     * initialization per parent account (N+1 statement amplification).
     */
    @Query("""
            SELECT a
            FROM AccountEntity a
            WHERE a.status = :status
            ORDER BY a.accountId ASC
            """)
    List<AccountEntity> findActiveAccountsLazy(@Param("status") String status);

    /**
     * Fixed pattern: fetches Account, LedgerEntry, and Counterparty in a single
     * SQL round-trip via JOIN FETCH, eliminating N+1 statement bursts regardless
     * of table cardinality.
     */
    @Query("""
            SELECT DISTINCT a
            FROM AccountEntity a
            JOIN FETCH a.ledgerEntries e
            JOIN FETCH e.counterparty c
            WHERE a.status = :status
              AND e.status = :entryStatus
            ORDER BY a.accountId ASC, e.postedAt DESC
            """)
    List<AccountEntity> findActiveAccountsWithGraph(
            @Param("status") String status,
            @Param("entryStatus") String entryStatus);

    /**
     * Composite-index-friendly ledger lookup: leads with account_id and status
     * before the range predicate on posted_at, matching
     * idx_ledger_account_status_posted (account_id, status, posted_at).
     */
    @EntityGraph(attributePaths = {"counterparty"})
    @Query("""
            SELECT e
            FROM LedgerEntryEntity e
            WHERE e.account.accountId = :accountId
              AND e.status = :status
              AND e.postedAt >= :since
            ORDER BY e.postedAt DESC
            """)
    List<LedgerEntryEntity> findRecentEntriesForAccount(
            @Param("accountId") Long accountId,
            @Param("status") String status,
            @Param("since") Instant since);

    /**
     * Leftmost-prefix violation: filters by status and posted_at without
     * account_id, preventing PostgreSQL, Oracle, and SQLite from seeking
     * idx_ledger_account_status_posted via its leading key.
     */
    @Query("""
            SELECT e
            FROM LedgerEntryEntity e
            WHERE e.status = :status
              AND e.postedAt >= :since
            ORDER BY e.postedAt DESC
            """)
    List<LedgerEntryEntity> findAllRecentByStatusNonLeading(
            @Param("status") String status,
            @Param("since") Instant since);
}
