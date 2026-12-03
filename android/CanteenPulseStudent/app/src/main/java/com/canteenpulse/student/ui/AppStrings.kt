package com.canteenpulse.student.ui

import com.canteenpulse.student.data.SessionStore

/**
 * Lightweight UI localization for English ("en") and Hindi ("hi").
 * Selected in Profile -> Language via [ServiceLocator.language].
 */
data class LocalizedStrings(
    val tabHome: String,
    val tabQueue: String,
    val tabMenu: String,
    val tabTrends: String,
    val tabProfile: String,
    val estimatedWait: String,
    val seeQueueDetails: String,
    val bestTimeToVisit: String,
    val todaysMenu: String,
    val viewFullMenu: String,
    val queueTitle: String,
    val queueSubtitle: String,
    val menuTitle: String,
    val menuSubtitle: String,
    val trendsTitle: String,
    val trendsSubtitle: String,
    val profileTitle: String,
    val signOut: String,
    val exitGuest: String,
    val crowdLow: String,
    val crowdModerate: String,
    val crowdHigh: String,
    val crowdUnknown: String,
    val freshLabel: String,
    val staleLabel: String,
) {
    fun crowdLabel(level: String?): String = when (level?.lowercase()) {
        "low" -> crowdLow
        "moderate" -> crowdModerate
        "high" -> crowdHigh
        else -> crowdUnknown
    }
}

object AppStrings {
    val english = LocalizedStrings(
        tabHome = "Home",
        tabQueue = "Queue",
        tabMenu = "Menu",
        tabTrends = "Trends",
        tabProfile = "Profile",
        estimatedWait = "Estimated wait",
        seeQueueDetails = "See queue details",
        bestTimeToVisit = "Best time to visit",
        todaysMenu = "Today's menu",
        viewFullMenu = "View full menu",
        queueTitle = "Queue",
        queueSubtitle = "Live estimate, quiet windows and recent trends",
        menuTitle = "Food menu",
        menuSubtitle = "Availability and prices published by the canteen",
        trendsTitle = "Trends",
        trendsSubtitle = "How busy the canteen has been",
        profileTitle = "Profile & settings",
        signOut = "Sign out",
        exitGuest = "Exit guest mode",
        crowdLow = "Low crowd",
        crowdModerate = "Moderate crowd",
        crowdHigh = "High crowd",
        crowdUnknown = "Unknown crowd",
        freshLabel = "fresh",
        staleLabel = "possibly outdated",
    )

    val hindi = LocalizedStrings(
        tabHome = "होम",
        tabQueue = "कतार",
        tabMenu = "मेनू",
        tabTrends = "रुझान",
        tabProfile = "प्रोफ़ाइल",
        estimatedWait = "अनुमानित प्रतीक्षा",
        seeQueueDetails = "कतार विवरण देखें",
        bestTimeToVisit = "जाने का सर्वोत्तम समय",
        todaysMenu = "आज का मेनू",
        viewFullMenu = "पूरा मेनू देखें",
        queueTitle = "कतार",
        queueSubtitle = "वर्तमान अनुमान, शांत समय और हाल के रुझान",
        menuTitle = "भोजन मेनू",
        menuSubtitle = "कैंटीन द्वारा प्रकाशित उपलब्धता और मूल्य",
        trendsTitle = "रुझान",
        trendsSubtitle = "हाल के दिनों में कैंटीन की भीड़",
        profileTitle = "प्रोफ़ाइल और सेटिंग्स",
        signOut = "साइन आउट",
        exitGuest = "अतिथि मोड छोड़ें",
        crowdLow = "कम भीड़",
        crowdModerate = "मध्यम भीड़",
        crowdHigh = "अधिक भीड़",
        crowdUnknown = "अज्ञात भीड़",
        freshLabel = "ताज़ा",
        staleLabel = "संभवतः पुराना",
    )

    fun forLanguage(code: String): LocalizedStrings =
        if (code == SessionStore.LANGUAGE_HINDI) hindi else english
}
