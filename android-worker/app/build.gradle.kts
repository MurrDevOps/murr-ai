plugins {
  alias(libs.plugins.android.application)
  alias(libs.plugins.compose.compiler)
  alias(libs.plugins.kotlin.serialization)
}

android {
  namespace = "com.meshworker.app"
  compileSdk = 36
  defaultConfig {
    applicationId = "com.meshworker.app"
    minSdk = 26
    targetSdk = 35
    versionCode = 2
    versionName = "1.2.0"

    val tsnetKey: String = run {
      val envVal = System.getenv("MURR_TSNET_KEY")?.trim()
      if (!envVal.isNullOrEmpty()) {
        envVal
      } else {
        val envFile = rootProject.file("../.env")
        if (envFile.exists()) {
          envFile.readLines()
            .map { it.trim() }
            .firstOrNull { it.startsWith("MURR_TSNET_KEY=") }
            ?.substringAfter("=")
            ?.trim()
            ?.trim('"', '\'')
            ?: ""
        } else {
          ""
        }
      }
    }
    buildConfigField("String", "TSNET_AUTH_KEY", "\"$tsnetKey\"")

    ndk {
      abiFilters += listOf("arm64-v8a")
    }
  }

  signingConfigs {
    create("release") {
      val ksPass: String = run {
        val envVal = System.getenv("MURR_KEYSTORE_PASS")?.trim()
        if (!envVal.isNullOrEmpty()) envVal
        else {
          val envFile = rootProject.file("../.env")
          if (envFile.exists()) {
            envFile.readLines().map { it.trim() }
              .firstOrNull { it.startsWith("MURR_KEYSTORE_PASS=") }
              ?.substringAfter("=")?.trim()?.trim('"', '\'') ?: ""
          } else ""
        }
      }
      val ksFile = file("../murr-release.jks")
      if (ksFile.exists() && ksPass.isNotEmpty()) {
        storeFile = ksFile
        storePassword = ksPass
        keyAlias = "murr_release"
        keyPassword = ksPass
      }
    }
  }

  buildTypes {
    release {
      isMinifyEnabled = false
      signingConfig = signingConfigs.getByName("release")
      proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "proguard-rules.pro")
    }
  }
  compileOptions {
    sourceCompatibility = JavaVersion.VERSION_17
    targetCompatibility = JavaVersion.VERSION_17
  }
  buildFeatures {
    compose = true
    aidl = false
    buildConfig = true
    shaders = false
  }

  packaging {
    jniLibs {
      useLegacyPackaging = true
    }
    resources {
      excludes += "/META-INF/{AL2.0,LGPL2.1}"
    }
  }
}

kotlin {
  jvmToolchain(17)
}

dependencies {
  val composeBom = platform(libs.androidx.compose.bom)
  implementation(composeBom)
  androidTestImplementation(composeBom)

  // Core Android dependencies
  implementation(libs.androidx.core.ktx)
  implementation(libs.androidx.lifecycle.runtime.ktx)
  implementation(libs.androidx.activity.compose)

  // Arch Components
  implementation(libs.androidx.lifecycle.runtime.compose)
  implementation(libs.androidx.lifecycle.viewmodel.compose)

  // Compose
  implementation(libs.androidx.compose.ui)
  implementation(libs.androidx.compose.ui.tooling.preview)
  implementation(libs.androidx.compose.material3)
  // Tooling
  debugImplementation(libs.androidx.compose.ui.tooling)
  // Instrumented tests
  androidTestImplementation(libs.androidx.compose.ui.test.junit4)
  debugImplementation(libs.androidx.compose.ui.test.manifest)

  // Local tests: jUnit, coroutines, Android runner
  testImplementation(libs.junit)
  testImplementation(libs.kotlinx.coroutines.test)

  // Instrumented tests: jUnit rules and runners
  androidTestImplementation(libs.androidx.test.core)
  androidTestImplementation(libs.androidx.test.ext.junit)
  androidTestImplementation(libs.androidx.test.runner)
  androidTestImplementation(libs.androidx.test.espresso.core)

  // Navigation
  implementation(libs.androidx.navigation3.ui)
  implementation(libs.androidx.navigation3.runtime)
  implementation(libs.androidx.lifecycle.viewmodel.navigation3)
}
