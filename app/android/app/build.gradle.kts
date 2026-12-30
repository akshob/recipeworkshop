import java.net.URI

plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("org.jetbrains.kotlin.plugin.compose")
    id("org.jetbrains.kotlin.plugin.serialization")
}

// API 35 runtime for Robolectric 4.14.1 and @Config(sdk = [35]). Resolve once
// through the project's mavenCentral(), not Robolectric's per-test HTTP fetcher.
val robolectricSdkRuntime by configurations.creating {
    isCanBeConsumed = false
    isCanBeResolved = true
    isTransitive = false
}
val robolectricSdkDirectory = layout.buildDirectory.dir("robolectric-sdk")
val prepareRobolectricSdk by tasks.registering(Sync::class) {
    from(robolectricSdkRuntime)
    into(robolectricSdkDirectory)
}

val catalogAssets = layout.buildDirectory.dir("generated/catalogAssets")
val prepareCatalog by tasks.registering(Copy::class) {
    val shared = rootProject.file("../shared/catalog.json")
    from(provider { if (shared.isFile) shared else file("src/main/catalog/catalog.json") })
    into(catalogAssets)
}
val demoCatalog = rootProject.file("../shared/catalog.demo.json")
val demoAssets = layout.buildDirectory.dir("generated/demoAssets")
val prepareDemoCatalog by tasks.registering(Copy::class) {
    from(provider {
        when {
            demoCatalog.isFile -> demoCatalog
            else -> file("src/main/catalog/catalog.json")
        }
    })
    rename { "catalog.json" }
    into(demoAssets)
}
val localSubmissionUrl = providers.gradleProperty("localSubmissionUrl").orElse("").get()
if (localSubmissionUrl.isNotEmpty()) {
    val endpoint = URI(localSubmissionUrl)
    require(endpoint.scheme in setOf("http", "https") && endpoint.host in setOf("localhost", "10.0.2.2"))
    require(endpoint.path == "/v1/submissions" && endpoint.rawQuery == null && endpoint.rawFragment == null)
    require(endpoint.rawUserInfo == null && (endpoint.port == -1 || endpoint.port in 1..65535))
}

android {
    namespace = "org.recipeworkshop.android"
    compileSdk = 35

    defaultConfig {
        applicationId = "org.recipeworkshop.android"
        minSdk = 26
        targetSdk = 35
        versionCode = 1
        versionName = "1.0"
        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"
    }
    buildTypes {
        debug {
            applicationIdSuffix = ".debug"
            versionNameSuffix = "-debug"
            buildConfigField("String", "LOCAL_SUBMISSION_URL", "\"$localSubmissionUrl\"")
            buildConfigField("boolean", "DEMO_CATALOG", demoCatalog.isFile.toString())
        }
        release {
            buildConfigField("String", "LOCAL_SUBMISSION_URL", "\"\"")
            buildConfigField("boolean", "DEMO_CATALOG", "false")
        }
    }
    buildFeatures {
        compose = true
        buildConfig = true
    }
    sourceSets["main"].assets.srcDir(catalogAssets)
    sourceSets["debug"].assets.srcDir(demoAssets)
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions { jvmTarget = "17" }
    lint {
        abortOnError = true
        checkReleaseBuilds = true
    }
    testOptions { unitTests.isIncludeAndroidResources = true }
}

tasks.named("preBuild").configure { dependsOn(prepareCatalog) }
tasks.matching { it.name == "preDebugBuild" }.configureEach { dependsOn(prepareDemoCatalog) }
tasks.withType<Test>().configureEach {
    dependsOn(prepareRobolectricSdk)
    inputs.files(robolectricSdkRuntime).withPropertyName("robolectricSdkRuntime")
    systemProperty("robolectric.offline", "true")
    systemProperty("robolectric.usePreinstrumentedJars", "true")
    systemProperty("robolectric.dependency.dir", robolectricSdkDirectory.get().asFile.absolutePath)
    systemProperty("recipeworkshop.releaseCatalog", catalogAssets.get().file("catalog.json").asFile.absolutePath)
    providers.gradleProperty("localWorkerTestUrl").orNull?.let {
        systemProperty("recipeworkshop.localWorker", it)
    }
}

dependencies {
    robolectricSdkRuntime("org.robolectric:android-all-instrumented:15-robolectric-12650502-i7")
    implementation(platform("androidx.compose:compose-bom:2025.04.01"))
    implementation("androidx.activity:activity-compose:1.10.1")
    implementation("androidx.compose.material3:material3")
    implementation("androidx.compose.material:material-icons-core")
    implementation("androidx.compose.ui:ui-tooling-preview")
    debugImplementation("androidx.compose.ui:ui-tooling")
    debugImplementation("androidx.compose.ui:ui-test-manifest")
    implementation("androidx.lifecycle:lifecycle-viewmodel-compose:2.9.0")
    implementation("androidx.lifecycle:lifecycle-runtime-compose:2.9.0")
    implementation("androidx.window:window:1.3.0")
    implementation("org.jetbrains.kotlinx:kotlinx-serialization-json:1.8.1")
    implementation("com.squareup.okhttp3:okhttp:4.12.0")
    testImplementation("junit:junit:4.13.2")
    testImplementation("org.robolectric:robolectric:4.14.1")
    testImplementation("androidx.compose.ui:ui-test-junit4")
    testImplementation("com.squareup.okhttp3:mockwebserver:4.12.0")
}
