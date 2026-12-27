package com.poetry.app

import android.app.Application
import com.poetry.app.data.PoetryDatabase
import com.poetry.app.data.PoetryRepository

class PoetryApplication : Application() {
    lateinit var database: PoetryDatabase
        private set
    lateinit var repository: PoetryRepository
        private set

    override fun onCreate() {
        super.onCreate()
        database = PoetryDatabase(this)
        repository = PoetryRepository(database)
    }
}
