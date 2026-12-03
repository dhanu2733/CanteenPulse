package com.canteenpulse.student

import com.canteenpulse.student.data.remote.ErrorEnvelopeDto
import com.canteenpulse.student.data.remote.QueueCurrentDto
import com.google.gson.Gson
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * JVM unit test: the DTO layer must parse exactly what the API contract documents,
 * including a missing observation and snake_case field names.
 */
class ApiContractParsingTest {

    private val gson = Gson()

    @Test
    fun `parses queue current payload with prediction`() {
        val payload = """
            {
              "canteen_id": 1,
              "observation": {
                "id": 12, "canteen_id": 1, "observed_at": "2026-11-16T12:30:00Z",
                "queue_length": 14, "active_counters": 3, "available_staff": 4,
                "recent_avg_service_time_sec": 45.0, "order_complexity": "mixed",
                "meal_period": "lunch", "remaining_wait_seconds": 450,
                "source": "manual", "notes": null, "is_demo": false
              },
              "prediction": {
                "estimated_remaining_wait_seconds": 384,
                "estimated_remaining_wait_minutes": 6.4,
                "confidence_lower_seconds": 300,
                "confidence_upper_seconds": 470,
                "crowd_level": "moderate",
                "model_name": "linear_regression",
                "model_version": "20261116T155246Z",
                "is_fallback": false,
                "n_training_samples": 521
              },
              "crowd_level": "moderate",
              "label_rule": "wait<300s low; <600s moderate; else high",
              "is_stale": false,
              "age_minutes": 4.2,
              "stale_after_minutes": 30,
              "recommended_visit": null,
              "source_notice": "Queue conditions are entered manually by canteen staff."
            }
        """.trimIndent()

        val parsed = gson.fromJson(payload, QueueCurrentDto::class.java)

        assertEquals(14, parsed.observation?.queueLength)
        assertEquals(3, parsed.observation?.activeCounters)
        assertEquals("moderate", parsed.crowdLevel)
        assertFalse(parsed.isStale)
        assertEquals(6.4, parsed.prediction?.remainingWaitMinutes ?: 0.0, 0.001)
        assertFalse(parsed.prediction?.isFallback ?: true)
        assertNull(parsed.recommendedVisit)
    }

    @Test
    fun `handles empty state without observation`() {
        val payload = """{"canteen_id": 1, "observation": null, "prediction": null, "is_stale": true}"""
        val parsed = gson.fromJson(payload, QueueCurrentDto::class.java)
        assertNull(parsed.observation)
        assertNull(parsed.prediction)
        assertTrue(parsed.isStale)
    }

    @Test
    fun `parses the api error envelope message`() {
        val payload = """{"error": {"code": 400, "message": "quantity_sold cannot exceed quantity_prepared"}}"""
        val parsed = gson.fromJson(payload, ErrorEnvelopeDto::class.java)
        assertEquals(400, parsed.error?.code)
        assertTrue(parsed.error?.message?.contains("cannot exceed") == true)
    }
}
